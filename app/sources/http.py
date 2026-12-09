"""The polite HTTP client every fetch in MarketGrind goes through.

Nothing in this project talks to the internet directly. Everything goes through
PoliteClient, which guarantees four things that are easy to forget one at a
time and embarrassing to get wrong at scale:

1. **We say who we are.** A real User-Agent with a contact URL, from config.
   We never pretend to be a browser. If a publisher wants to block us they
   should be able to, and they should know who to contact.
2. **robots.txt is checked and obeyed**, with the result cached per host so we
   do not re-fetch it on every article.
3. **One request at a time per domain, with a gap between them.** A hundred
   sources collected in parallel must never become a hundred requests to one
   newspaper.
4. **Timeouts and bounded retries**, so one slow government site cannot hold
   up a collection run.
"""

from __future__ import annotations

import threading
import time
import urllib.robotparser
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

from app.config import get_settings
from app.logging import get_logger

log = get_logger("http")
settings = get_settings()

# Retrying these is worth it: they are transient by definition.
RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})


@dataclass(slots=True)
class FetchResult:
    """What came back. Never raises -- callers inspect `ok` and `error`.

    A collection run touches dozens of sources and one of them being down is
    normal, not exceptional. Returning a result rather than raising keeps the
    caller's loop simple and makes "record the failure and carry on" the
    natural thing to write.
    """

    url: str
    ok: bool
    status: int | None = None
    content: bytes | None = None
    content_type: str | None = None
    elapsed_ms: int = 0
    error: str | None = None
    # True when robots.txt told us not to fetch this. Distinct from a failure:
    # nothing is broken and retrying will not help.
    disallowed: bool = False

    @property
    def text(self) -> str:
        if not self.content:
            return ""
        # Pakistani news sites are inconsistent about declaring encodings, and
        # several serve ISO-8859-1 headers over UTF-8 bytes. Try the strict
        # reading first and fall back rather than throwing away the page.
        for encoding in ("utf-8", "cp1252", "latin-1"):
            try:
                return self.content.decode(encoding)
            except UnicodeDecodeError:
                continue
        return self.content.decode("utf-8", errors="replace")


class _DomainThrottle:
    """Enforces a minimum gap between requests to the same host.

    One of these for the whole process, below, rather than one per client.
    The promise in the module docstring -- one request at a time per domain
    -- used to be kept per `PoliteClient`, and the worker runs collection,
    extraction and notice reading at the same time, each with a client of
    its own. Three clients meant three throttles that had never heard of
    each other, and a newspaper could get three requests at once from a
    process that believed it was sending one. The same mistake, and the same
    fix, as `app/analysis/pace.py` made for the model providers.
    """

    def __init__(self) -> None:
        self._last_request: dict[str, float] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def _lock_for(self, host: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(host, threading.Lock())

    def wait(self, host: str, gap: float) -> None:
        # Holding the per-host lock for the whole sleep is what serialises
        # requests to that host. Different hosts never block each other.
        self._lock_for(host).acquire()
        try:
            elapsed = time.monotonic() - self._last_request.get(host, 0.0)
            if elapsed < gap:
                time.sleep(gap - elapsed)
        finally:
            self._last_request[host] = time.monotonic()
            self._lock_for(host).release()

    def last_request_at(self, host: str) -> float | None:
        """When this process last spoke to a host, on the monotonic clock."""
        with self._lock_for(host):
            return self._last_request.get(host)

    def clear(self) -> None:
        with self._guard:
            self._last_request.clear()
            self._locks.clear()


#: The one throttle in this process. Every client waits on it, whichever
#: job built the client.
_throttle = _DomainThrottle()

#: robots.txt, parsed, per "scheme://host", shared for the same reason as the
#: throttle: a site's rules do not depend on which of our jobs is asking, and
#: fetching the file once per client is one more request than it should be.
#: None means we tried and could not read it.
_robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
_robots_guard = threading.Lock()


def reset() -> None:
    """Forget every host's last request and every cached robots.txt.

    For tests, which must not be made to wait on a gap that an earlier test
    opened, nor read a robots.txt that an earlier test cached.
    """
    _throttle.clear()
    with _robots_guard:
        _robots.clear()


class PoliteClient:
    """A shared HTTP client. Create one per process and reuse it.

    "Shared" is about connections, not politeness: two clients are as polite
    as one, because the throttle and the robots cache live on the module.
    """

    def __init__(
        self,
        user_agent: str | None = None,
        timeout: float | None = None,
        per_domain_delay: float | None = None,
        respect_robots: bool | None = None,
    ) -> None:
        self.user_agent = user_agent or settings.user_agent
        self.timeout = timeout if timeout is not None else settings.http_timeout_seconds
        self.respect_robots = (
            settings.respect_robots_txt if respect_robots is None else respect_robots
        )
        self.per_domain_delay = (
            per_domain_delay
            if per_domain_delay is not None
            else settings.per_domain_delay_seconds
        )
        self._client = httpx.Client(
            timeout=httpx.Timeout(self.timeout),
            follow_redirects=True,
            headers={
                "User-Agent": self.user_agent,
                "Accept": "application/rss+xml, application/atom+xml, application/xml, "
                "text/xml, text/html, application/pdf;q=0.9, */*;q=0.5",
                "Accept-Language": "en-PK, en;q=0.9, ur;q=0.5",
            },
            # Sites that are down should fail fast rather than hold a slot.
            limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
        )

    # -- robots -------------------------------------------------------------

    def _robots_for(self, scheme: str, host: str):
        """Fetch and cache robots.txt for a host. None means we could not read it."""
        key = f"{scheme}://{host}"
        with _robots_guard:
            if key in _robots:
                return _robots[key]

        parser: urllib.robotparser.RobotFileParser | None = None
        try:
            _throttle.wait(host, self.per_domain_delay)
            response = self._client.get(f"{key}/robots.txt")
            if response.status_code == 200:
                parser = urllib.robotparser.RobotFileParser()
                parser.parse(response.text.splitlines())
            elif response.status_code in (401, 403):
                # A protected robots.txt is not permission to crawl. Treat it
                # as unreadable, which means we do not assume we are welcome.
                parser = None
            # 404 means no robots.txt, which conventionally means no
            # restrictions. parser stays None and is_allowed() permits.
        except Exception as exc:
            log.debug("robots.txt unreadable", extra={"host": host, "detail": str(exc)[:120]})

        with _robots_guard:
            _robots[key] = parser
        return parser

    def is_allowed(self, url: str) -> bool:
        """May we fetch this URL?

        A missing or unreadable robots.txt permits the fetch -- that is the
        convention, and the alternative would make us unable to read a site
        whose robots.txt is merely misconfigured. An explicit Disallow is
        always obeyed.
        """
        if not self.respect_robots:
            return True
        parsed = urlparse(url)
        if not parsed.hostname:
            return False
        parser = self._robots_for(parsed.scheme or "https", parsed.netloc)
        if parser is None:
            return True
        return parser.can_fetch(self.user_agent, url)

    def crawl_delay(self, url: str) -> float | None:
        """The delay the site asked for, if it asked for one. We honour it when
        it is longer than ours."""
        parsed = urlparse(url)
        parser = self._robots_for(parsed.scheme or "https", parsed.netloc)
        if parser is None:
            return None
        try:
            delay = parser.crawl_delay(self.user_agent)
            return float(delay) if delay is not None else None
        except Exception:
            return None

    # -- fetching -----------------------------------------------------------

    def get(
        self,
        url: str,
        *,
        timeout: float | None = None,
        max_retries: int = 2,
        delay: float | None = None,
        check_robots: bool = True,
    ) -> FetchResult:
        """Fetch a URL politely. Never raises."""
        started = time.monotonic()

        if check_robots and not self.is_allowed(url):
            log.info("skipped by robots.txt", extra={"url": url})
            return FetchResult(
                url=url, ok=False, disallowed=True, error="disallowed by robots.txt"
            )

        host = urlparse(url).netloc
        # If the site publishes a Crawl-delay longer than ours, use theirs.
        requested = self.crawl_delay(url) if check_robots else None
        effective_delay = max(filter(None, [delay, requested])) if (delay or requested) else None

        last_error: str | None = None
        last_status: int | None = None

        for attempt in range(max_retries + 1):
            _throttle.wait(
                host,
                self.per_domain_delay if effective_delay is None else effective_delay,
            )
            try:
                response = self._client.get(
                    url, timeout=httpx.Timeout(timeout or self.timeout)
                )
                last_status = response.status_code

                if response.status_code in RETRYABLE_STATUS and attempt < max_retries:
                    # Back off, and give a 429 extra room: it is a request to
                    # slow down, not a failure.
                    backoff = (2**attempt) * (3 if response.status_code == 429 else 1)
                    log.debug(
                        "retrying",
                        extra={"url": url, "status": response.status_code, "sleep": backoff},
                    )
                    time.sleep(backoff)
                    continue

                elapsed = int((time.monotonic() - started) * 1000)
                ok = 200 <= response.status_code < 300
                return FetchResult(
                    url=str(response.url),
                    ok=ok,
                    status=response.status_code,
                    content=response.content if ok else None,
                    content_type=response.headers.get("content-type"),
                    elapsed_ms=elapsed,
                    error=None if ok else f"HTTP {response.status_code}",
                )

            except Exception as exc:
                last_error = f"{type(exc).__name__}: {str(exc)[:160]}"
                if attempt < max_retries:
                    time.sleep(2**attempt)
                    continue

        return FetchResult(
            url=url,
            ok=False,
            status=last_status,
            elapsed_ms=int((time.monotonic() - started) * 1000),
            error=last_error or (f"HTTP {last_status}" if last_status else "unknown error"),
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "PoliteClient":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

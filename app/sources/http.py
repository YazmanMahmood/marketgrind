"""The polite HTTP client every fetch in MarketGrind goes through.

Nothing in this project talks to the internet directly. Everything goes through
PoliteClient, which guarantees five things that are easy to forget one at a
time and embarrassing to get wrong at scale:

1. **We say who we are.** A real User-Agent with a contact URL, from config.
   We never pretend to be a browser. If a publisher wants to block us they
   should be able to, and they should know who to contact.
2. **robots.txt is checked and obeyed**, with the result cached per host for
   a day so we do not re-fetch it on every article.
3. **One request at a time per domain, with a gap between them.** A hundred
   sources collected in parallel must never become a hundred requests to one
   newspaper.
4. **Timeouts, bounded retries and a bounded body**, so one slow government
   site cannot hold up a collection run and one enormous page cannot hold
   the worker's memory.
5. **Only public addresses.** Some of the URLs this client is handed were
   typed by a reader or named by a model -- a company's website, a link on a
   page we fetched. A fetch of `http://169.254.169.254/` or `http://10.0.0.5/`
   from inside the network would hand whoever supplied the address whatever
   that host answers. Every hop, including each redirect, is checked.
"""

from __future__ import annotations

import ipaddress
import socket
import threading
import time
import urllib.robotparser
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import httpx

from app.config import get_settings
from app.logging import get_logger

log = get_logger("http")
settings = get_settings()

# Retrying these is worth it: they are transient by definition.
RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})

#: The most of a body we will hold. A news page is tens of kilobytes and a
#: tender PDF a few megabytes; anything past this is not something we read.
MAX_BODY_BYTES = 8 * 1024 * 1024

#: Redirect hops we follow by hand, each checked like a first request.
MAX_REDIRECTS = 5

#: How long a cached robots.txt is trusted, and how long a failure to read
#: one stands before we try again. A failure used to be cached for the life
#: of the process, which turned one timeout into "allow everything, forever".
ROBOTS_TTL_SECONDS = 24 * 60 * 60
ROBOTS_FAILURE_TTL_SECONDS = 60 * 60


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
    # True for a 304: the document is the one we already have. `ok` is True
    # and `content` is None, because nothing failed and nothing was sent.
    not_modified: bool = False
    # The validators a 200 came with, to send back next time so the server
    # can answer 304. Either may be absent; many sites send neither.
    etag: str | None = None
    last_modified: str | None = None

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


# -- where we are willing to go ---------------------------------------------


def _is_public_address(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped is not None:
        return _is_public_address(str(ip.ipv4_mapped))
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def literal_host_problem(url: str) -> str | None:
    """What is wrong with a URL before any lookup: the scheme, a missing
    host, a local name, or an address written as a private IP literal.

    Enough for validating what a reader or a model typed, where resolving
    the name would be a network call in the middle of a request. The fetch
    itself goes through `public_host_problem`, which resolves as well.
    """
    try:
        parsed = urlparse(url)
        host = parsed.hostname
        parsed.port
    except ValueError:
        return "bad url"
    if parsed.scheme not in ("http", "https"):
        return f"scheme {parsed.scheme or 'none'} is not fetched"
    if not host:
        return "no host"
    if host == "localhost" or host.endswith(".localhost") or host.endswith(".local"):
        return "local host"
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return None
    return None if _is_public_address(host) else f"private address ({host})"


def public_host_problem(url: str, *, resolve: bool = True) -> str | None:
    """Why this URL must not be fetched, or None when it may be.

    Resolves the host and refuses anything that lands on a private, loopback,
    link-local or otherwise internal address. The check is per hop: a public
    site that answers with a redirect to an internal one is caught when the
    redirect is followed, because it comes back through here.
    """
    problem = literal_host_problem(url)
    if problem or not resolve:
        return problem
    parsed = urlparse(url)
    host = parsed.hostname or ""
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        return f"does not resolve: {str(exc)[:80]}"
    addresses = {info[4][0] for info in infos}
    if not addresses:
        return "does not resolve"
    for address in addresses:
        if not _is_public_address(address):
            return f"resolves to a private address ({address})"
    return None


def is_public_url(url: str) -> bool:
    """Whether a URL points somewhere this client would be willing to fetch."""
    return public_host_problem(url) is None


# -- politeness state, shared by every client in the process ----------------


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

#: robots.txt, parsed, per "scheme://host", with the time it was read, shared
#: for the same reason as the throttle: a site's rules do not depend on which
#: of our jobs is asking. A parser of None means we tried and could not read
#: it, which stands for an hour rather than for ever.
_robots: dict[str, tuple[urllib.robotparser.RobotFileParser | None, float]] = {}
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
        max_body_bytes: int = MAX_BODY_BYTES,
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
        self.max_body_bytes = max_body_bytes
        #: Whether a host is looked up before it is fetched. Off only in
        #: tests, which fetch made-up names through a fake transport.
        self.resolve_hosts = True
        self._client = httpx.Client(
            timeout=httpx.Timeout(self.timeout),
            # Followed by hand in `get`, so that every hop is checked against
            # robots.txt, the throttle and the private-address guard.
            follow_redirects=False,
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
        now = time.monotonic()
        with _robots_guard:
            cached = _robots.get(key)
            if cached is not None:
                parser, read_at = cached
                ttl = ROBOTS_TTL_SECONDS if parser is not None else ROBOTS_FAILURE_TTL_SECONDS
                if now - read_at < ttl:
                    return parser

        parser: urllib.robotparser.RobotFileParser | None = None
        try:
            # Through `get` without the robots check, so a robots.txt that
            # redirects (http to https, apex to www) is followed, and every
            # hop is held to the same address guard as any other fetch.
            response = self.get(
                f"{key}/robots.txt", timeout=self.timeout, max_retries=0, check_robots=False
            )
            if response.status == 200 and response.content is not None:
                parser = urllib.robotparser.RobotFileParser()
                parser.parse(response.text.splitlines())
            elif response.status in (401, 403):
                # A protected robots.txt is not permission to crawl. Treat it
                # as unreadable, which means we do not assume we are welcome.
                parser = None
            elif response.status is None:
                log.warning(
                    "robots.txt unreadable", extra={"host": host, "detail": response.error}
                )
            # 404 means no robots.txt, which conventionally means no
            # restrictions. parser stays None and is_allowed() permits.
        except Exception as exc:
            log.warning("robots.txt unreadable", extra={"host": host, "detail": str(exc)[:120]})

        with _robots_guard:
            _robots[key] = (parser, now)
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

    def _read(
        self, url: str, *, timeout: float, headers: dict[str, str] | None = None
    ) -> FetchResult:
        """One request, streamed, bounded by size and by a deadline.

        Never raises for an HTTP status; raises for a transport failure so
        `get` can decide whether to retry. A redirect comes back as its
        status with `content` None and the target in `url`. A 304 comes
        back as a success with no content and `not_modified` set.
        """
        started = time.monotonic()
        deadline = started + timeout * 3
        # The per-request headers are passed only when there are any, so a
        # client stub that knows nothing of them keeps working.
        extra = {"headers": headers} if headers else {}
        with self._client.stream("GET", url, timeout=httpx.Timeout(timeout), **extra) as response:
            status = response.status_code
            content_type = response.headers.get("content-type")
            elapsed = lambda: int((time.monotonic() - started) * 1000)  # noqa: E731
            if status == 304:
                # Checked before the redirect branch, which 304 would
                # otherwise fall into by number.
                return FetchResult(
                    url=url, ok=True, status=status, content_type=content_type,
                    elapsed_ms=elapsed(), not_modified=True,
                )
            if 300 <= status < 400:
                location = response.headers.get("location")
                return FetchResult(
                    url=urljoin(url, location) if location else url,
                    ok=False, status=status, content_type=content_type,
                    elapsed_ms=elapsed(), error=f"HTTP {status}",
                )
            if not (200 <= status < 300):
                # An error page is not read: nothing in it is ours to keep,
                # and a large one would be reported as "too large" instead
                # of as the status it is.
                return FetchResult(
                    url=url, ok=False, status=status, content_type=content_type,
                    elapsed_ms=elapsed(), error=f"HTTP {status}",
                )
            declared = response.headers.get("content-length")
            if declared and declared.isdigit() and int(declared) > self.max_body_bytes:
                return FetchResult(
                    url=url, ok=False, status=status, content_type=content_type,
                    elapsed_ms=elapsed(),
                    error=f"response too large ({int(declared) // 1024} KB)",
                )
            chunks: list[bytes] = []
            size = 0
            for chunk in response.iter_bytes():
                size += len(chunk)
                if size > self.max_body_bytes:
                    return FetchResult(
                        url=url, ok=False, status=status, content_type=content_type,
                        elapsed_ms=elapsed(),
                        error=f"response too large (over {self.max_body_bytes // 1024} KB)",
                    )
                if time.monotonic() > deadline:
                    return FetchResult(
                        url=url, ok=False, status=status, content_type=content_type,
                        elapsed_ms=elapsed(),
                        error=f"gave up after {int(timeout * 3)}s of slow response",
                    )
                chunks.append(chunk)
            ok = 200 <= status < 300
            return FetchResult(
                url=str(response.url),
                ok=ok,
                status=status,
                content=b"".join(chunks) if ok else None,
                content_type=content_type,
                elapsed_ms=elapsed(),
                error=None if ok else f"HTTP {status}",
                etag=(response.headers.get("etag") or None) if ok else None,
                last_modified=(response.headers.get("last-modified") or None) if ok else None,
            )

    def get(
        self,
        url: str,
        *,
        timeout: float | None = None,
        max_retries: int = 2,
        delay: float | None = None,
        check_robots: bool = True,
        etag: str | None = None,
        last_modified: str | None = None,
    ) -> FetchResult:
        """Fetch a URL politely. Never raises.

        `etag` and `last_modified` are what the server sent last time. When
        either is given the request is conditional, and an unchanged
        document comes back as a 304 with no body -- which is what makes
        polling sixty feeds every quarter hour cheap for the publisher.
        """
        started = time.monotonic()
        conditional: dict[str, str] = {}
        if etag:
            conditional["If-None-Match"] = etag
        if last_modified:
            conditional["If-Modified-Since"] = last_modified
        current = url
        last_error: str | None = None
        last_status: int | None = None

        for _hop in range(MAX_REDIRECTS + 1):
            problem = public_host_problem(current, resolve=self.resolve_hosts)
            if problem:
                log.info("refused to fetch", extra={"url": current[:200], "reason": problem})
                return FetchResult(
                    url=current, ok=False,
                    elapsed_ms=int((time.monotonic() - started) * 1000),
                    error=f"refused: {problem}",
                )

            if check_robots and not self.is_allowed(current):
                log.info("skipped by robots.txt", extra={"url": current})
                return FetchResult(
                    url=current, ok=False, disallowed=True, error="disallowed by robots.txt"
                )

            host = urlparse(current).netloc
            # If the site publishes a Crawl-delay longer than ours, use theirs.
            requested = self.crawl_delay(current) if check_robots else None
            effective_delay = (
                max(filter(None, [delay, requested])) if (delay or requested) else None
            )

            result: FetchResult | None = None
            for attempt in range(max_retries + 1):
                _throttle.wait(
                    host,
                    self.per_domain_delay if effective_delay is None else effective_delay,
                )
                try:
                    result = self._read(
                        current, timeout=timeout or self.timeout, headers=conditional or None
                    )
                    last_status = result.status
                    if result.status in RETRYABLE_STATUS and attempt < max_retries:
                        # Back off, and give a 429 extra room: it is a request
                        # to slow down, not a failure.
                        backoff = (2**attempt) * (3 if result.status == 429 else 1)
                        log.debug(
                            "retrying",
                            extra={"url": current, "status": result.status, "sleep": backoff},
                        )
                        time.sleep(backoff)
                        result = None
                        continue
                    break
                except Exception as exc:
                    last_error = f"{type(exc).__name__}: {str(exc)[:160]}"
                    if attempt < max_retries:
                        time.sleep(2**attempt)
                        continue

            if result is None:
                break

            if result.status is not None and 300 <= result.status < 400 and result.url != current:
                # Followed by hand: the next hop starts the loop again and is
                # checked like a first request.
                current = result.url
                continue

            result.elapsed_ms = int((time.monotonic() - started) * 1000)
            return result

        return FetchResult(
            url=current,
            ok=False,
            status=last_status,
            elapsed_ms=int((time.monotonic() - started) * 1000),
            error=last_error
            or (
                "too many redirects"
                if last_status is not None and 300 <= last_status < 400
                else f"HTTP {last_status}" if last_status else "unknown error"
            ),
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "PoliteClient":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

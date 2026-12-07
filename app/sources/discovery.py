"""Finding and proving a source's feed, so that nothing is ever guessed.

The rule from the brief is that feed URLs are never invented. This module is
how that rule is kept: for each domain it tries, in order,

1. **robots.txt** -- are we allowed here at all, and is a sitemap advertised;
2. **the homepage's <link rel="alternate">** tags -- the correct, declared way
   to find a feed;
3. **conventional paths** -- /feed, /rss.xml and the rest, because a great many
   Pakistani sites run WordPress and have a feed without advertising it.

Every candidate is then *parsed*. A URL only becomes a feed_url in
sources.yaml if feedparser returned real entries with titles and links from it.
A 200 response is not proof: several sites answer /feed with an HTML error page
and a cheerful 200.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urljoin

import feedparser

from app.logging import get_logger
from app.sources.http import PoliteClient

log = get_logger("discovery")

#: Tried in this order. The first few cover WordPress, which is most of the
#: Pakistani news web; the rest cover Blogger, Drupal and hand-rolled setups.
COMMON_FEED_PATHS: tuple[str, ...] = (
    "/feed/",
    "/feed",
    "/rss",
    "/rss.xml",
    "/feed.xml",
    "/atom.xml",
    "/index.xml",
    "/?feed=rss2",
    "/rss/feed",
    "/feeds/posts/default",
)

_LINK_TAG = re.compile(
    r"""<link[^>]+rel=["']alternate["'][^>]*>""", re.IGNORECASE | re.VERBOSE
)
_HREF = re.compile(r"""href=["']([^"']+)["']""", re.IGNORECASE)
_TYPE = re.compile(r"""type=["']([^"']+)["']""", re.IGNORECASE)

FEED_CONTENT_TYPES = ("rss", "atom", "xml")


@dataclass
class FeedCandidate:
    url: str
    entries: int
    title: str | None = None
    sample_titles: list[str] = field(default_factory=list)
    # How we found it, for the report: "declared" is better evidence than
    # "guessed a common path and it happened to work".
    found_by: str = "probe"


@dataclass
class DomainReport:
    """Everything learned about one domain. This is what the report prints."""

    domain: str
    robots_reachable: bool = False
    robots_allows_us: bool = True
    crawl_delay: float | None = None
    homepage_status: int | None = None
    feeds: list[FeedCandidate] = field(default_factory=list)
    tried: list[tuple[str, str]] = field(default_factory=list)  # (url, outcome)
    error: str | None = None

    @property
    def best_feed(self) -> FeedCandidate | None:
        """The feed with the most entries, preferring a declared one."""
        if not self.feeds:
            return None
        return sorted(
            self.feeds,
            key=lambda f: (f.found_by == "declared", f.entries),
            reverse=True,
        )[0]

    @property
    def verdict(self) -> str:
        if self.error:
            return "error"
        if not self.robots_allows_us:
            return "blocked-by-robots"
        if self.feeds:
            return "rss"
        if self.homepage_status and 200 <= self.homepage_status < 300:
            return "html-only"
        return "unsupported"


def parse_feed(content: bytes, url: str) -> FeedCandidate | None:
    """Parse bytes as a feed. Returns None unless it has real entries.

    feedparser is forgiving by design and will happily return a result for an
    HTML page, so the test is not "did it parse" but "did it yield entries that
    have both a title and a link".
    """
    try:
        parsed = feedparser.parse(content)
    except Exception:
        return None

    entries = [
        entry
        for entry in getattr(parsed, "entries", [])
        if getattr(entry, "title", None) and getattr(entry, "link", None)
    ]
    if not entries:
        return None

    return FeedCandidate(
        url=url,
        entries=len(entries),
        title=getattr(parsed.feed, "title", None) if hasattr(parsed, "feed") else None,
        sample_titles=[e.title.strip()[:110] for e in entries[:3]],
    )


_HREF = re.compile(r"""href\s*=\s*["']([^"']+)["']""", re.IGNORECASE)


def links_in(html: str, base_url: str) -> list[str]:
    """Every absolute link on a page, in the order they appear.

    Deliberately cruder than a parser: we want every link, including ones
    inside markup too broken for a tree builder to keep. It lives here
    rather than in either caller because the social engine and the newsroom
    finder both read a company's homepage, and two copies would drift.
    """
    out: list[str] = []
    seen: set[str] = set()
    for href in _HREF.findall(html or ""):
        href = href.strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        absolute = urljoin(base_url, href)
        if absolute not in seen:
            seen.add(absolute)
            out.append(absolute)
    return out


def find_declared_feeds(html: str, base_url: str) -> list[str]:
    """Pull feed URLs out of a page's <link rel="alternate"> tags."""
    found: list[str] = []
    for tag in _LINK_TAG.findall(html):
        type_match = _TYPE.search(tag)
        href_match = _HREF.search(tag)
        if not href_match:
            continue
        declared_type = (type_match.group(1) if type_match else "").lower()
        if not any(marker in declared_type for marker in FEED_CONTENT_TYPES):
            continue
        url = urljoin(base_url, href_match.group(1).strip())
        if url not in found:
            found.append(url)
    return found


def _reachable_base(domain: str, client: PoliteClient, report: DomainReport) -> str:
    """Pick the base URL that answers: the bare domain, or the www host.

    Only falls back to www when the bare name fails to *connect* at all. A 403
    or a 404 means something is listening and that is the right address -- the
    site is simply refusing us, and trying www would not change that.
    """
    bare = f"https://{domain}"
    if domain.startswith("www."):
        return bare

    probe = client.get(bare, check_robots=False, max_retries=0)
    if probe.status is not None:
        report.tried.append((bare, f"HTTP {probe.status}"))
        return bare

    # Nothing answered. Try the www host before giving up on the domain.
    www = f"https://www.{domain}"
    retry = client.get(www, check_robots=False, max_retries=0)
    report.tried.append((bare, f"no connection ({(probe.error or '')[:40]})"))
    if retry.status is not None:
        report.tried.append((www, f"HTTP {retry.status} -- using this host"))
        report.domain = f"www.{domain}"
        return www

    report.tried.append((www, f"no connection ({(retry.error or '')[:40]})"))
    return bare


def investigate(
    domain: str,
    client: PoliteClient,
    extra_candidates: list[str] | None = None,
    max_probes: int = 6,
) -> DomainReport:
    """Work out how, or whether, a domain can be collected.

    `max_probes` caps how many conventional paths we try. We are knocking on a
    stranger's door; there is no call to knock ten times when three have
    already been answered with 404.
    """
    report = DomainReport(domain=domain)

    # -- 0. which address actually answers? ----------------------------------
    # A good number of Pakistani government sites only serve the www host; the
    # bare domain does not resolve or refuses the connection. Probing only the
    # bare name made eight Tier 1 regulators look unreachable when they were
    # merely at a different address.
    base = _reachable_base(domain, client, report)

    # -- 1. robots.txt --------------------------------------------------------
    robots = client.get(f"{base}/robots.txt", check_robots=False, max_retries=1)
    report.robots_reachable = robots.ok
    report.robots_allows_us = client.is_allowed(base)
    report.crawl_delay = client.crawl_delay(base)
    report.tried.append((f"{base}/robots.txt", f"HTTP {robots.status or 'error'}"))

    if not report.robots_allows_us:
        log.info("robots.txt disallows us", extra={"domain": domain})
        return report

    # -- 2. feeds the site declares on its homepage --------------------------
    homepage = client.get(base, max_retries=1)
    report.homepage_status = homepage.status
    report.tried.append((base, f"HTTP {homepage.status or 'error'}"))

    declared: list[str] = []
    if homepage.ok:
        declared = find_declared_feeds(homepage.text, base)

    for url in declared[:4]:
        result = client.get(url, max_retries=1)
        if not result.ok or not result.content:
            report.tried.append((url, f"HTTP {result.status or 'error'}"))
            continue
        candidate = parse_feed(result.content, url)
        report.tried.append((url, f"{candidate.entries} entries" if candidate else "not a feed"))
        if candidate:
            candidate.found_by = "declared"
            report.feeds.append(candidate)

    # A declared feed is authoritative. Stop knocking.
    if report.feeds:
        return report

    # -- 3. conventional paths ------------------------------------------------
    for path in list(extra_candidates or []) + list(COMMON_FEED_PATHS[:max_probes]):
        url = path if path.startswith("http") else f"{base}{path}"
        if any(url == tried for tried, _ in report.tried):
            continue
        result = client.get(url, max_retries=0)
        if not result.ok or not result.content:
            report.tried.append((url, f"HTTP {result.status or 'error'}"))
            continue
        candidate = parse_feed(result.content, url)
        report.tried.append((url, f"{candidate.entries} entries" if candidate else "not a feed"))
        if candidate:
            report.feeds.append(candidate)
            break  # one working feed per domain is enough to enable it

    return report

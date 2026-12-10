"""Collecting what a competitor publishes about itself.

The free one. No API key, no developer account, no paid tier and nobody's
permission to ask for: a company's press page is published in order to be
read, and reading it politely is what the collector already does for forty
newspapers.

**Why this is worth more than the platforms.** §5 asks us to analyse product
announcements, partnerships, hiring, expansion and new locations. For a
Pakistani firm those appear on its own website before they appear anywhere
else, and often *only* there -- a cement plant's expansion is a press release
and a careers page long before it is an Instagram post. The platforms that
would carry it are the ones that charge for access or forbid it outright.
This source has neither problem and better provenance: a company announcing
its own expansion is first-party evidence, the strongest kind this product
can hold.

**Nothing new in the pipeline.** A newsroom is registered as an ordinary
`Source`, so collection, body extraction, analysis, company matching and
development building all work unchanged. That is the whole design -- the
cheapest competitor intelligence available is the pipeline already built,
pointed at one more kind of page.

**Nothing is guessed.** Feed discovery goes through `app/sources/discovery.py`,
which parses every candidate before believing it; a 200 response is not
proof, as several sites answer /feed with a cheerful HTML error page. A
company with no feed and no findable press page is recorded as exactly that
rather than approximated.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.logging import get_logger
from app.models.enums import Category, Language, SourceMethod, SourceStatus
from app.models.source import Source
from app.models.user import TrackedCompany
from app.sources import discovery as site
from app.sources.normalize import normalize_company

log = get_logger("newsroom")

#: Where a company puts its announcements, best first. A press release
#: carries more than a vacancy, so /news outranks /careers -- both are worth
#: having, and only one page is registered per company.
NEWSROOM_HINTS: tuple[str, ...] = (
    "news", "press", "media", "newsroom", "announcements", "updates",
    "blog", "events", "careers", "jobs",
)

_HINT = re.compile("|".join(NEWSROOM_HINTS), re.IGNORECASE)

#: A company writing about itself is first-party on what it announced and not
#: a neutral observer of its market. High enough to be believed on its own
#: announcements, below every newspaper so an independent report of the same
#: event outranks the company's account of it.
CREDIBILITY = 65

#: Tier 5: collected after the regulators and the newspapers. A press release
#: arriving an hour behind a wire story costs nobody anything, and the budget
#: belongs to the sources that break news.
TIER = "5"

#: Companies do not publish hourly, and a stranger's server should not be
#: asked to prove it four times an hour.
INTERVAL_MINUTES = 360


@dataclass
class Newsroom:
    """What we found on one company's site, and what we could not."""

    company_id: int
    domain: str
    feed_url: str | None = None
    page_url: str | None = None
    limitation: str = ""
    #: Every path tried and what came back, so a failure can be read rather
    #: than guessed at. The courtesy sources.yaml already pays.
    tried: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.feed_url or self.page_url)

    @property
    def method(self) -> SourceMethod:
        return SourceMethod.RSS if self.feed_url else SourceMethod.HTML


def domain_of(company: TrackedCompany) -> str | None:
    """The bare hostname of a company's website."""
    site_url = (company.website or "").strip()
    if not site_url:
        return None
    if not site_url.startswith(("http://", "https://")):
        site_url = f"https://{site_url}"
    host = (urlsplit(site_url).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host or None


def press_pages(html: str, base_url: str) -> list[str]:
    """Links on a page that look like a newsroom, best first."""
    found: list[tuple[int, str]] = []
    seen: set[str] = set()
    base_host = (urlsplit(base_url).hostname or "").lower()

    for url in site.links_in(html, base_url):
        host = (urlsplit(url).hostname or "").lower()
        # Their own site only. A "news" link pointing at a PR wire is that
        # wire's page, and registering it would attribute every company on
        # it to this one.
        if host != base_host:
            continue
        path = urlsplit(url).path.lower()
        if not path or path == "/":
            continue
        match = _HINT.search(path)
        if match is None:
            continue
        canonical = url.split("#")[0].rstrip("/")
        if canonical in seen:
            continue
        seen.add(canonical)
        found.append((NEWSROOM_HINTS.index(match.group(0).lower()), canonical))

    found.sort()
    return [url for _, url in found]


def discover(company: TrackedCompany, client=None) -> Newsroom:
    """Find how this company's announcements can be collected.

    A feed if it has one, a press page if it does not, and a plain statement
    of the problem if neither. Touches only the company's own domain.
    """
    domain = domain_of(company)
    if domain is None:
        return Newsroom(
            company_id=company.id,
            domain="",
            limitation=(
                "We have no website for this company, so there is nothing to "
                "collect from. Add their website and we will look."
            ),
        )

    if client is None:
        from app.sources.http import PoliteClient

        # A client we built is ours to close; one the caller lent us is
        # theirs. Built here and never closed, each discovery leaked a
        # connection pool for the life of the process.
        with PoliteClient() as owned:
            return discover(company, owned)

    # Feeds first, through the module that proves them: `investigate` checks
    # robots, reads the declared <link rel="alternate"> tags, tries the
    # conventional paths, and parses every candidate before believing it.
    report = site.investigate(domain, client)
    found = Newsroom(company_id=company.id, domain=domain)
    found.tried = [f"{url} -> {outcome}" for url, outcome in report.tried]

    if not report.robots_allows_us:
        found.limitation = (
            f"{domain} asks automated readers not to fetch it, so we have "
            "not. Nothing is collected from this company's website."
        )
        return found

    best = report.best_feed
    if best is not None:
        found.feed_url = best.url
        log.info("newsroom feed found", extra={"company": company.name, "feed": best.url})
        return found

    # No feed. Look for a press page instead: an HTML source is worse than a
    # feed and a great deal better than nothing.
    home = client.get(f"https://{domain}/")
    if getattr(home, "ok", False):
        pages = press_pages(home.text, home.url)
        if pages:
            found.page_url = pages[0]
            log.info(
                "newsroom page found",
                extra={"company": company.name, "page": pages[0]},
            )
            return found

    found.limitation = (
        f"{domain} publishes no feed we could parse and links no press or "
        "news page from its homepage. Nothing is collected from it."
    )
    return found


def slug_for(company: TrackedCompany, domain: str) -> str:
    """A stable source slug, prefixed so a company newsroom is never mistaken
    for a newspaper in the admin list."""
    base = normalize_company(company.name).replace(" ", "-") or domain.split(".")[0]
    return f"co-{base}"[:80]


def register(db: Session, company: TrackedCompany, found: Newsroom) -> Source | None:
    """Put a discovered newsroom into the source table.

    Returns the row, or None when there was nothing to register. Idempotent:
    running discovery again updates the existing row rather than adding a
    second, and `enabled` is only set when the row is created -- an admin who
    switched a noisy newsroom off should not find it back on tomorrow.
    """
    if not found.ok:
        return None

    slug = slug_for(company, found.domain)
    row = db.scalars(select(Source).where(Source.slug == slug)).first()
    created = row is None
    if row is None:
        row = Source(slug=slug, status=SourceStatus.UNKNOWN)
        db.add(row)

    row.name = f"{company.name} (company)"[:160]
    row.domain = found.domain[:160]
    row.tier = TIER
    row.tier_rank = int(TIER) * 10
    row.category = Category.OTHER
    row.language = Language.ENGLISH
    row.method = found.method
    row.feed_url = found.feed_url
    row.page_url = found.page_url
    row.credibility = CREDIBILITY
    row.fetch_interval_minutes = INTERVAL_MINUTES
    row.country = _market_of(db, company)
    row.notes = (
        f"The company's own newsroom, discovered from {found.domain}. "
        "First-party on what it announced; not a neutral source on its market."
    )
    if created:
        row.enabled = True

    db.commit()
    log.info(
        "newsroom registered",
        extra={"company": company.name, "slug": slug, "stored": created},
    )
    return row


def _market_of(db: Session, company: TrackedCompany) -> str:
    """The market of the reader who watches this company, so the articles
    its newsroom yields are matched to readers in that market."""
    from app import countries
    from app.models.user import User

    reader = db.get(User, company.user_id)
    profile = getattr(reader, "profile", None)
    return countries.by_code(getattr(profile, "country", None)).code


def refresh(db: Session, company: TrackedCompany, client=None) -> Newsroom:
    """Discover and register in one step."""
    found = discover(company, client)
    register(db, company, found)
    return found


def source_for(db: Session, company: TrackedCompany) -> Source | None:
    """The registered newsroom for this company, if there is one."""
    domain = domain_of(company)
    if domain is None:
        return None
    return db.scalars(
        select(Source).where(Source.slug == slug_for(company, domain))
    ).first()

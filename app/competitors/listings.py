"""A listed competitor's own announcements, read from the stock exchange.

Every company quoted on the Pakistan Stock Exchange is obliged to post its
material information on the exchange's data portal: results, dividends,
board decisions, capital expenditure, management changes. It is dated, it
is first-party, and it is the one place a competitor says what it is doing
in its own words and on the record -- which is more than a newspaper
paragraph that happens to name the company.

Two steps, and neither asks a model. `find_symbols` reads the exchange's
own directory of eligible scrips -- every listed company with its symbol,
on one page -- and matches a reader's confirmed companies against it by
normalised name; a near match (the first word only) is believed only after
the company page is fetched and found to carry that name. `register` then
puts the page into the source table as a PSX source, and the collector
reads it with everything else.

The directory came after a day on which both model providers were out of
quota and a model-based lookup filled in nothing. A ticker is a fact the
exchange publishes; asking a language model to remember it was the wrong
tool even when the model was answering.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.logging import get_logger
from app.models.enums import (
    Category,
    DevelopmentKind,
    Language,
    SourceMethod,
    SourceStatus,
    Verification,
    WatchStatus,
)
from app.models.source import Source
from app.models.user import TrackedCompany, User
from app.sources.normalize import normalize_company

log = get_logger("listings")

PORTAL = "https://dps.psx.com.pk/company/"
#: Every scrip eligible for trading, with its symbol and registered name.
#: Server-rendered; 570-odd anchors of the form
#: <a href="/company/ILP" data-name="Interloop Limited">.
DIRECTORY = "https://dps.psx.com.pk/eligible-scrips"
DOMAIN = "dps.psx.com.pk"
TIER = "5"
CREDIBILITY = 80
#: Once a day. A listed company posts a handful of announcements a month;
#: the portal is a shared public service and there is nothing to gain by
#: asking it more often.
INTERVAL_MINUTES = 1440

_SYMBOL = re.compile(r"^[A-Z0-9]{2,8}$")
_DIRECTORY_ROW = re.compile(
    r'href="/company/(?P<symbol>[A-Z0-9]{2,8})"[^>]*\bdata-name="(?P<name>[^"]+)"'
)


def page_for(symbol: str) -> str:
    return f"{PORTAL}{symbol}"


@dataclass(frozen=True)
class Listing:
    symbol: str
    name: str


def parse_directory(html: str) -> list[Listing]:
    """Every (symbol, name) on the eligible-scrips page, deduplicated.

    A symbol with a suffix after a hyphen (ILP-DEC) is a futures contract on
    the same company and is dropped; the company page is the plain symbol's.
    """
    import html as html_text

    seen: set[str] = set()
    found: list[Listing] = []
    for match in _DIRECTORY_ROW.finditer(html):
        symbol = match.group("symbol")
        if "-" in symbol or symbol in seen:
            continue
        name = html_text.unescape(match.group("name")).strip()
        if not name:
            continue
        seen.add(symbol)
        found.append(Listing(symbol=symbol, name=name))
    return found


def directory(client) -> list[Listing]:
    """The directory as the portal serves it now, or [] when it cannot be read."""
    try:
        page = client.get(DIRECTORY)
    except Exception:  # noqa: BLE001 -- the portal being down is "no directory today"
        return []
    if not page.ok or not page.text:
        return []
    return parse_directory(page.text)


def match_listing(company_name: str, listings: list[Listing]) -> tuple[Listing | None, bool]:
    """The listing for this company, and whether it is an exact match.

    Exact means the normalised names agree ("Nishat Mills" and "Nishat
    Mills Limited" normalise to the same thing). Failing that, a listing
    whose first word is the company's first word is offered -- but only
    when there is exactly one such listing, because "Sapphire" alone would
    otherwise pick between Sapphire Fibres and Sapphire Textile Mills by
    luck -- and the caller must verify it against the company page.
    """
    wanted = normalize_company(company_name)
    if not wanted:
        return None, False
    by_name = {normalize_company(item.name): item for item in listings}
    if wanted in by_name:
        return by_name[wanted], True
    first = wanted.split(" ")[0]
    candidates = [
        item for key, item in by_name.items() if key.split(" ")[0] == first
    ]
    if len(candidates) == 1:
        return candidates[0], False
    return None, False


def find_symbols(db: Session, user: User, client=None) -> int:
    """Give each of this reader's confirmed companies its PSX symbol, where
    the exchange's directory has one. Returns how many were filled in."""
    from app.sources.http import PoliteClient

    rows = list(
        db.scalars(
            select(TrackedCompany).where(
                TrackedCompany.user_id == user.id,
                TrackedCompany.status == WatchStatus.CONFIRMED,
                TrackedCompany.psx_symbol.is_(None),
            )
        )
    )
    if not rows:
        return 0

    if client is None:
        with PoliteClient() as owned:
            return find_symbols(db, user, owned)

    listings = directory(client)
    if not listings:
        log.warning("psx directory unreadable; symbols not looked up")
        return 0

    filled = 0
    for row in rows:
        listing, exact = match_listing(row.name, listings)
        if listing is None:
            continue
        if not exact and not page_names(client, listing.symbol, row.name):
            continue
        row.psx_symbol = listing.symbol
        filled += 1
    if filled:
        db.commit()
    log.info("psx symbols found", extra={"user_id": user.id, "count": filled})
    return filled


def page_names(client, symbol: str, company_name: str) -> bool:
    """Whether the portal page for `symbol` is this company's.

    The page title reads "Interloop Limited (ILP) ..."; the first word of
    the company's name must be in it. A symbol the model misremembered
    opens somebody else's page, and that is the one mistake this must not
    make: it would file a stranger's results under a competitor's name.
    """
    from app.sources.handlers import parse_psx_company_page

    try:
        page = client.get(page_for(symbol))
    except Exception:  # noqa: BLE001 -- a network failure is "not verified", not a crash
        return False
    if not page.ok or not page.content:
        return False
    name, found_symbol, _rows = parse_psx_company_page(page.text, page_for(symbol))
    if not name or (found_symbol and found_symbol != symbol):
        return False
    first = normalize_company(company_name).split(" ")[0]
    return bool(first) and first in normalize_company(name).split(" ")


def slug_for(symbol: str) -> str:
    return f"psx-{symbol.lower()}"


def register(db: Session, company: TrackedCompany) -> Source | None:
    """Put a company's PSX page into the source table. Idempotent; `enabled`
    is only set when the row is created, so an admin who switched one off
    does not find it back on tomorrow."""
    symbol = (company.psx_symbol or "").strip().upper()
    if not symbol:
        return None

    slug = slug_for(symbol)
    row = db.scalars(select(Source).where(Source.slug == slug)).first()
    created = row is None
    if row is None:
        row = Source(slug=slug, status=SourceStatus.UNKNOWN)
        db.add(row)

    row.name = f"{company.name} (PSX {symbol})"[:160]
    row.domain = DOMAIN
    row.tier = TIER
    row.tier_rank = int(TIER) * 10
    row.category = Category.OTHER
    row.language = Language.ENGLISH
    row.method = SourceMethod.PSX
    row.feed_url = None
    row.page_url = page_for(symbol)
    row.credibility = CREDIBILITY
    row.fetch_interval_minutes = INTERVAL_MINUTES
    # The exchange is Pakistan's, so its filings are Pakistani news.
    row.country = "PK"
    row.notes = (
        "The company's own announcements on the Pakistan Stock Exchange data "
        "portal: results, dividends, board decisions, material information. "
        "First-party and dated; what it chose to disclose, not what anyone "
        "found out."
    )
    if created:
        row.enabled = True

    db.commit()
    log.info("psx source registered", extra={"company": company.name, "slug": slug, "stored": created})
    return row


#: What kind of thing an announcement title describes. The exchange's
#: vocabulary is small and formal, which is what makes a rule safe here.
_KINDS: tuple[tuple[DevelopmentKind, re.Pattern[str]], ...] = (
    (DevelopmentKind.FINANCIAL, re.compile(
        r"financial result|quarterly report|annual report|half.?year|dividend|"
        r"bonus share|right share|accounts|profit|loss", re.IGNORECASE)),
    (DevelopmentKind.HIRING, re.compile(
        r"appointment|election of director|chief executive|resignation|"
        r"chairperson|chairman", re.IGNORECASE)),
    (DevelopmentKind.EXPANSION, re.compile(
        r"capex|expansion|new plant|capacity|bmr|project|investment in", re.IGNORECASE)),
    (DevelopmentKind.PARTNERSHIP, re.compile(
        r"acquisition|merger|joint venture|agreement|subsidiary|disposal|"
        r"transaction", re.IGNORECASE)),
    (DevelopmentKind.REGULATORY, re.compile(
        r"penalt|notice of|compliance|secp|regulat|licen", re.IGNORECASE)),
)


def kind_of(title: str) -> DevelopmentKind:
    for kind, pattern in _KINDS:
        if pattern.search(title or ""):
            return kind
    return DevelopmentKind.OTHER


def record_announcements(db: Session, limit: int = 400) -> int:
    """Put every stored PSX announcement on the timeline of the companies
    that watch it. Returns how many developments were written.

    A newspaper paragraph about a company has to be read by a model before
    the timeline can say what the company did, because the sentence has to
    be found and quoted. An exchange filing is different: the title *is*
    the statement, it is dated by the exchange, and the company itself made
    it. So it goes on the timeline as REPORTED with the filing's own words
    as evidence, the day it is collected -- which is also the day both
    model providers can be out of quota.
    """
    from sqlalchemy.dialects.postgresql import insert

    from app.models.content import Article
    from app.models.user import CompanyDevelopment

    rows = db.execute(
        select(Article, Source.slug)
        .join(Source, Source.id == Article.source_id)
        .where(Source.method == SourceMethod.PSX)
        .order_by(Article.published_at.desc().nullslast())
        .limit(limit)
    ).all()
    if not rows:
        return 0

    by_symbol: dict[str, list[TrackedCompany]] = {}
    for company in db.scalars(
        select(TrackedCompany).where(
            TrackedCompany.status == WatchStatus.CONFIRMED,
            TrackedCompany.psx_symbol.is_not(None),
        )
    ):
        by_symbol.setdefault(company.psx_symbol.upper(), []).append(company)

    written = 0
    for article, slug in rows:
        symbol = slug.split("-", 1)[1].upper() if "-" in slug else ""
        watchers = by_symbol.get(symbol) or []
        if not watchers:
            continue
        title = (article.title or "")
        headline = title.split(f"({symbol}):", 1)[1].strip() if f"({symbol}):" in title else title
        if not headline:
            continue
        when = article.published_at or article.fetched_at
        for company in watchers:
            stored = db.execute(
                insert(CompanyDevelopment)
                .values(
                    tracked_company_id=company.id,
                    article_id=article.id,
                    kind=kind_of(headline),
                    verification=Verification.REPORTED,
                    headline=headline[:300],
                    evidence=f"Announced to the Pakistan Stock Exchange: {headline}"[:2000],
                    location=None,
                    occurred_on=when.date() if when else None,
                    amount=None,
                    amount_unit=None,
                )
                .on_conflict_do_nothing(constraint="uq_development_scope")
                .returning(CompanyDevelopment.id)
            ).all()
            written += len(stored)
    if written:
        db.commit()
    log.info("psx announcements recorded as developments", extra={"count": written})
    return written


def refresh_all(db: Session, limit: int = 30) -> tuple[int, int]:
    """Symbols for every reader who has a confirmed company without one, then
    a source for every company that has one. Returns (symbols found, sources
    registered or refreshed)."""
    user_ids = list(
        db.scalars(
            select(TrackedCompany.user_id)
            .where(
                TrackedCompany.status == WatchStatus.CONFIRMED,
                TrackedCompany.psx_symbol.is_(None),
            )
            .distinct()
            .limit(limit)
        )
    )
    from app.sources.http import PoliteClient

    found = 0
    if user_ids:
        with PoliteClient() as client:
            for user_id in user_ids:
                user = db.get(User, user_id)
                if user is None or not user.is_active:
                    continue
                found += find_symbols(db, user, client)

    registered = 0
    listed = list(
        db.scalars(
            select(TrackedCompany).where(
                TrackedCompany.status == WatchStatus.CONFIRMED,
                TrackedCompany.psx_symbol.is_not(None),
            )
        )
    )
    for company in listed:
        if register(db, company) is not None:
            registered += 1
    return found, registered

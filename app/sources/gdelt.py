"""GDELT as a source: a search over the world's news, asked two questions.

The GDELT Project indexes online news in sixty-odd languages and offers the
DOC 2.0 API over the last three months of it, free and without a key
(https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/). It is not a
publisher: every hit is a headline, a URL, the publishing domain, the time
GDELT saw it, a language and a source country. That is exactly the shape of
a `RawItem`, and nothing more is kept. The URL goes through the same
extraction, de-duplication and analysis as a feed entry, so a story we
already have from a newspaper's own RSS is recognised by its canonical URL
and merges into the same story rather than appearing twice.

Two families of query, each a `Source` row so the collector's scheduling,
fetch log and admin page all apply without a special case:

  **A watched company.** Its name and every alias, as exact phrases in one
  OR group, over the last three days. One source per confirmed company,
  slug `gdelt-company-<id>`, refreshed every three hours.

  **A market's industry topics.** For each launched market and each
  industry, the topic phrases that move that industry's costs, restricted
  to outlets in that country (`sourcecountry:`), over the last day. One
  source per (country, industry), refreshed every six hours.

Manners. GDELT asks for no more than one request every five seconds; the
per-domain throttle in `PoliteClient` enforces it with `delay=5`, and a pass
fetches at most `GDELT_MAX_QUERIES_PER_PASS` of these sources, the rest
waiting for the next pass. Every call lands in `source_fetch_log` like any
other fetch.

Credibility. GDELT vouches for nothing about a domain. When a hit's domain
is one of our own configured sources, the article is stored under that
source and inherits its tier and credibility; the collector does that in
`store_item`. Otherwise it is stored under the GDELT source row itself,
which is tier 6 with low credibility, and `app/alerts/send.py` refuses to
send an immediate alert for an article whose only source is that row. It
still reaches the feed, labelled by the domain it came from.

Nothing here reads the article body from GDELT, because GDELT does not
serve it. The extractor fetches the publisher's page, politely, as always.
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass
from urllib.parse import urlencode

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.business.industries import INDUSTRIES, Industry
from app.config import get_settings
from app.countries import launched_countries
from app.logging import get_logger
from app.models.enums import (
    Category,
    Language,
    SourceMethod,
    SourceStatus,
    Topic,
    WatchStatus,
)
from app.models.source import Source
from app.models.user import TrackedCompany
from app.sources.schema import FetchOutcome, RawItem, SourceDef, SourceType, Validators

log = get_logger("gdelt")

API = "https://api.gdeltproject.org/api/v2/doc/doc"
DOMAIN = "api.gdeltproject.org"

#: GDELT's own request: no more than one every five seconds. Enforced by the
#: shared per-host throttle, which serialises every request to this host
#: from this process and sleeps out the gap.
MIN_GAP_SECONDS = 5.0

#: The API returns 75 by default and up to 250. Seventy-five is plenty for a
#: three-day window on one company and keeps the response small.
MAX_RECORDS = 75

#: Collected after every first-party and newspaper source. A search index
#: is the last word on nothing.
TIER = "6"
TIER_RANK = 60

#: What an article from an unrecognised domain is worth. Low: a newspaper we
#: have never heard of, found through a search index, may be a wire copy or
#: a content farm, and nothing here can tell which. A hit from a domain we
#: do configure is stored under that source and takes its credibility.
CREDIBILITY = 30

COMPANY_INTERVAL_MINUTES = 180
COMPANY_TIMESPAN = "3d"
TOPIC_INTERVAL_MINUTES = 360
TOPIC_TIMESPAN = "1d"

SLUG_COMPANY = "gdelt-company-"
SLUG_TOPIC = "gdelt-"

#: The names GDELT's `sourcecountry:` operator takes: the country's name
#: with the spaces removed, lower-case (or its FIPS code, which for these
#: seven happens to equal the ISO code). Spelled out so a new market is a
#: visible addition rather than a guess.
GDELT_COUNTRY: dict[str, str] = {
    "PK": "pakistan",
    "SA": "saudiarabia",
    "AE": "unitedarabemirates",
    "QA": "qatar",
    "OM": "oman",
    "KW": "kuwait",
    "BH": "bahrain",
}

#: What to search for, per topic. Exact phrases a headline about the topic
#: would carry. Short on purpose: GDELT scores relevance over the whole
#: article, and a long OR group over common words matches everything.
TOPIC_TERMS: dict[Topic, tuple[str, ...]] = {
    Topic.FUEL: ("petrol price", "diesel price", "fuel price"),
    Topic.EXCHANGE_RATE: ("exchange rate", "rupee", "interbank"),
    Topic.INTEREST_RATE_SBP: ("policy rate", "interest rate", "State Bank"),
    Topic.TAX_FBR: ("FBR", "sales tax", "income tax", "withholding tax"),
    Topic.IMPORT_DUTY_CUSTOMS: ("customs duty", "import duty", "regulatory duty"),
    Topic.SANCTIONS: ("sanctions",),
    Topic.SUPPLY_DISRUPTION: ("shortage", "supply disruption", "port congestion"),
    Topic.ROAD_CLOSURE_PROTEST: ("road closed", "protest", "strike"),
    Topic.COMMODITY_PRICES: ("cotton price", "steel price", "cement price", "sugar price"),
    Topic.REGULATION_SECP: ("SECP",),
    Topic.STOCK_MARKET_PSX: ("PSX", "stock exchange"),
    Topic.ENERGY_TARIFFS: ("electricity tariff", "gas tariff", "NEPRA", "OGRA"),
    Topic.TENDERS: ("tender", "procurement"),
}

#: The languages the pipeline reads. A hit in any other language is dropped
#: at parse time; GDELT reports the language it found the article in.
READ_LANGUAGES = frozenset({"english", "urdu"})


# -- queries --------------------------------------------------------------------


def _phrase(text: str) -> str:
    """An exact phrase for the query. Inner quotes are dropped; GDELT has no
    escape for them and a name is never improved by one."""
    cleaned = " ".join(text.replace('"', " ").split())
    return f'"{cleaned}"'


def _or_group(phrases: list[str]) -> str:
    """One phrase on its own, several in GDELT's `(a OR b)` group. Groups
    cannot nest, so a caller builds at most one."""
    seen: list[str] = []
    for phrase in phrases:
        if phrase and phrase not in seen:
            seen.append(phrase)
    if not seen:
        return ""
    if len(seen) == 1:
        return seen[0]
    return "(" + " OR ".join(seen) + ")"


def company_query(company: TrackedCompany) -> str:
    """The company by every name it goes by, anywhere in the world's press."""
    names = [company.name, *(alias.alias for alias in getattr(company, "aliases", []) or [])]
    return _or_group([_phrase(name) for name in names if name and len(name.strip()) >= 3])


def topic_query(industry: Industry, country_code: str) -> str:
    """This industry's topics, in this country's outlets.

    Returns "" for a country GDELT has no name for here, or an industry
    with no topics -- which the caller treats as "no source".
    """
    country = GDELT_COUNTRY.get(country_code.upper())
    if not country:
        return ""
    phrases: list[str] = []
    for topic in industry.topics:
        phrases.extend(_phrase(term) for term in TOPIC_TERMS.get(topic, ()))
    group = _or_group(phrases)
    if not group:
        return ""
    return f"{group} sourcecountry:{country}"


def url_for(query: str, timespan: str) -> str:
    """The full request URL. Kept on the source row as its `feed_url`, so
    the handler fetches it like any other address and the admin page can
    show exactly what is asked."""
    return API + "?" + urlencode(
        {
            "query": query,
            "mode": "artlist",
            "format": "json",
            "maxrecords": MAX_RECORDS,
            "timespan": timespan,
            "sort": "datedesc",
        }
    )


# -- the answer -----------------------------------------------------------------


def _seen_at(value: str | None) -> dt.datetime | None:
    """GDELT's `seendate`, "20261217T063000Z", as an aware datetime. Anything
    else is None rather than a guess; the extractor may find the real date."""
    if not value:
        return None
    try:
        return dt.datetime.strptime(value.strip(), "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.UTC)
    except ValueError:
        return None


def parse(payload: dict | list | None, company_name: str | None = None) -> list[RawItem]:
    """The articles in an `artlist` JSON answer, as items.

    Metadata only: title, URL, when GDELT saw it, and in `extra` the
    publishing domain (so the collector can file the article under a source
    we know), the language and the source country. A hit without a URL or
    a title is nothing; a hit in a language the pipeline does not read is
    dropped here rather than stored and left pending for ever.
    """
    if not isinstance(payload, dict):
        return []
    items: list[RawItem] = []
    seen: set[str] = set()
    for hit in payload.get("articles") or []:
        if not isinstance(hit, dict):
            continue
        url = (hit.get("url") or "").strip()
        title = " ".join((hit.get("title") or "").split())
        if not url.startswith("http") or not title or url in seen:
            continue
        language = (hit.get("language") or "").strip().lower()
        if language and language not in READ_LANGUAGES:
            continue
        seen.add(url)
        extra = {
            "publisher_domain": (hit.get("domain") or "").strip().lower() or None,
            "language": language or None,
            "source_country": (hit.get("sourcecountry") or "").strip() or None,
        }
        if company_name:
            extra["company_name"] = company_name
        items.append(
            RawItem(
                url=url,
                title=title[:1000],
                published_at=_seen_at(hit.get("seendate")),
                extra=extra,
            )
        )
    return items


class GdeltSource(SourceType):
    """The handler: fetch the source's URL, read the JSON, hand back items.

    `feed_url` is the complete API request, written by `register_*` below.
    The company a company-source is about is read from the row's name
    (`"<company> · news search"`), the same way the PSX handler reads a
    company off its page title: the item then names the company, so the
    "you track this company" rule and the competitor timeline see the
    article before any model has.
    """

    method = SourceMethod.GDELT

    def fetch(
        self, source: SourceDef, client, validators: Validators | None = None
    ) -> FetchOutcome:
        if not source.feed_url:
            return FetchOutcome(items=[], ok=False, error="no feed_url configured")

        result = client.get(
            source.feed_url,
            timeout=source.timeout_seconds,
            max_retries=source.max_retries,
            # Never faster than GDELT asks, whatever the source row says.
            delay=max(MIN_GAP_SECONDS, float(source.polite_delay_seconds)),
        )
        if not result.ok or not result.content:
            return FetchOutcome(
                items=[], ok=False, status=result.status,
                elapsed_ms=result.elapsed_ms, error=result.error,
            )
        try:
            payload = json.loads(result.text)
        except ValueError:
            # GDELT answers a malformed or too-short query with a sentence
            # in text/html, not an error status. Report the start of it.
            return FetchOutcome(
                items=[], ok=False, status=result.status, elapsed_ms=result.elapsed_ms,
                error=f"not JSON: {result.text[:120].strip()}",
            )

        company = company_name_of(source)
        items = parse(payload, company_name=company)
        return FetchOutcome(
            items=items, ok=True, status=result.status, elapsed_ms=result.elapsed_ms
        )


NAME_SUFFIX = " (news search)"


def company_name_of(source: SourceDef | Source) -> str | None:
    """The company a company-search source is about, from its name."""
    if not (source.slug or "").startswith(SLUG_COMPANY):
        return None
    name = source.name or ""
    if name.endswith(NAME_SUFFIX):
        name = name[: -len(NAME_SUFFIX)]
    return name.strip() or None


# -- registering the sources ------------------------------------------------------


@dataclass
class SyncStats:
    companies: int = 0
    topics: int = 0
    created: int = 0

    @property
    def total(self) -> int:
        return self.companies + self.topics


def _upsert(db: Session, slug: str, **fields) -> tuple[Source, bool]:
    """Create or update one GDELT source row. Returns it, and whether it
    was created.

    `enabled` is set only on creation, as the newsroom and PSX sources do:
    an admin who switched a noisy query off should not find it back on at
    the next sync.
    """
    row = db.scalars(select(Source).where(Source.slug == slug)).first()
    created = row is None
    if row is None:
        row = Source(slug=slug, status=SourceStatus.UNKNOWN, enabled=True)
        db.add(row)
    row.domain = DOMAIN
    row.tier = TIER
    row.tier_rank = TIER_RANK
    row.language = Language.ENGLISH
    row.method = SourceMethod.GDELT
    row.page_url = None
    row.credibility = CREDIBILITY
    row.polite_delay_seconds = int(MIN_GAP_SECONDS)
    for key, value in fields.items():
        setattr(row, key, value)
    return row, created


def register_company(db: Session, company: TrackedCompany) -> Source | None:
    query = company_query(company)
    if not query:
        return None
    slug = f"{SLUG_COMPANY}{company.id}"
    row, _ = _upsert(
        db,
        slug,
        name=f"{company.name} (news search)"[:160],
        category=Category.OTHER,
        feed_url=url_for(query, COMPANY_TIMESPAN),
        fetch_interval_minutes=COMPANY_INTERVAL_MINUTES,
        country=_market_of(company),
        notes=(
            "GDELT's index of the world's news, searched for this company by "
            "name and alias over the last three days. Metadata only; the "
            "article is read from the publisher's own page. A domain we do "
            "not configure is stored under this row at low credibility."
        ),
    )
    return row


def register_topics(
    db: Session, industry: Industry, country_code: str, *, has_readers: bool = True
) -> Source | None:
    """One saved search per (market, industry). Switched off for a market
    nobody reads from: the articles would be collected, analysed and
    matched against no one, which is load on publishers for nothing. The
    row is kept and switched back on the day a reader signs up there; an
    admin's override still wins either way."""
    query = topic_query(industry, country_code)
    if not query:
        return None
    slug = f"{SLUG_TOPIC}{country_code.lower()}-{industry.slug}"
    row, _ = _upsert(
        db,
        slug,
        name=f"{industry.label} topics, {country_code.upper()} press (news search)"[:160],
        category=Category.ECONOMY,
        feed_url=url_for(query, TOPIC_TIMESPAN),
        fetch_interval_minutes=TOPIC_INTERVAL_MINUTES,
        country=country_code.upper(),
        notes=(
            f"GDELT's index searched for the topics that move {industry.label.lower()} "
            f"costs, in outlets GDELT places in {country_code.upper()}, over the last "
            "day. Metadata only; a domain we do not configure is stored under this "
            "row at low credibility."
        ),
    )
    row.enabled = has_readers
    return row


def _market_of(company: TrackedCompany) -> str:
    user = getattr(company, "user", None)
    profile = getattr(user, "profile", None) if user is not None else None
    code = getattr(profile, "country", None) or getattr(user, "country", None)
    return (code or "PK").upper()[:2]


def sync(db: Session) -> SyncStats:
    """Make the GDELT source rows match the watchlists and the launched
    markets. Idempotent and cheap; called from `sync_sources` so every
    collection pass sees the current companies."""
    stats = SyncStats()
    if not get_settings().gdelt_collection:
        return stats

    companies = db.scalars(
        select(TrackedCompany).where(
            TrackedCompany.status == WatchStatus.CONFIRMED, TrackedCompany.enabled.is_(True)
        )
    ).all()
    for company in companies:
        before = db.scalars(
            select(Source.id).where(Source.slug == f"{SLUG_COMPANY}{company.id}")
        ).first()
        if register_company(db, company) is not None:
            stats.companies += 1
            if before is None:
                stats.created += 1

    read_from = markets_with_readers(db)
    for country in launched_countries():
        for industry in INDUSTRIES:
            slug = f"{SLUG_TOPIC}{country.code.lower()}-{industry.slug}"
            before = db.scalars(select(Source.id).where(Source.slug == slug)).first()
            row = register_topics(
                db, industry, country.code, has_readers=country.code in read_from
            )
            if row is not None:
                stats.topics += 1
                if before is None:
                    stats.created += 1

    db.commit()
    log.info(
        "gdelt sources synced",
        extra={"companies": stats.companies, "topics": stats.topics, "new_rows": stats.created},
    )
    return stats


def markets_with_readers(db: Session) -> frozenset[str]:
    """The launched markets at least one active account reads from. The
    home market is always in, so a fresh installation collects something
    before its first reader arrives."""
    from app.models.user import BusinessProfile, User

    codes = {
        (code or "").upper()
        for code in db.scalars(
            select(BusinessProfile.country)
            .join(User, User.id == BusinessProfile.user_id)
            .where(User.is_active.is_(True))
            .distinct()
        ).all()
    }
    codes.discard("")
    codes.add("PK")
    return frozenset(codes)


def cap_per_pass(sources: list[Source], cap: int) -> list[Source]:
    """At most `cap` GDELT sources in one pass; everything else untouched.

    The due list arrives sorted by tier, so the GDELT rows are already at
    the end and the ones dropped are the ones that waited least. A dropped
    source is still due next pass.
    """
    kept: list[Source] = []
    taken = 0
    for source in sources:
        if source.method == SourceMethod.GDELT:
            if taken >= cap:
                continue
            taken += 1
        kept.append(source)
    return kept

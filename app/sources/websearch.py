"""A web search, behind one small interface, with a budget.

Competitor discovery for a small business cannot rest on our own article
corpus alone: a six-van courier's rivals are rarely in the newspaper. A
web search finds them, and the rule that makes that safe is the same one
the classifier follows -- the model may only choose from what the search
returned, by index, and every company it chooses is then checked against
its own homepage before it is stored. The search result itself is never
stored: what is kept is our own record (name, verified website, the URL
that proved it).

**Provider.** Tavily (https://tavily.com), on its free "Researcher" plan:
1,000 credits a month, a basic search costing one, no card. Read on 17
December 2026: the Platform Terms (last updated 4 May 2026) license the
service "solely for Customer's internal business purposes, including for
integration with Customer Applications", contain no clause on retaining
results and no attribution requirement, and the Acceptable Use Policy
forbids scraping or indexing the service itself by automated means --
which a few hundred ordinary API calls a month, each answered with a
derived record of ours, is not. The queries we send become "Customer
Input", which Tavily may retain; they carry the industry, products and
city from a profile and never a name, an email or a figure. Any other
provider is one class implementing `SearchProvider`.

**Budget.** Credits are counted in the database, per reader per month and
for everyone per month, below the plan's allowance so a surge cannot
exhaust it. When either is reached, discovery skips the search and says
so, and the admin LLM page shows the ledger.

**Off by default.** With no key configured there is no provider, and
discovery works as it did: our corpus first, the model's recall last and
labelled.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Protocol

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.logging import get_logger

log = get_logger("websearch")

TAVILY_URL = "https://api.tavily.com/search"
TAVILY_TIMEOUT_SECONDS = 20.0


class SearchError(RuntimeError):
    """The provider did not answer usefully. Carries no key and no query."""


@dataclass(frozen=True)
class SearchHit:
    """One result, as transient as the response it came in."""

    title: str
    url: str
    snippet: str
    published_at: dt.datetime | None = None


class SearchProvider(Protocol):
    name: str
    #: Credits one call of `search` spends.
    cost_per_query: int

    @property
    def configured(self) -> bool: ...

    def search(
        self, query: str, *, max_results: int = 8, country: str | None = None
    ) -> list[SearchHit]: ...


class TavilyProvider:
    """POST https://api.tavily.com/search with a bearer key.

    Basic depth (one credit), `topic: general` so `country` can boost the
    reader's own market, no raw content and no generated answer -- the
    model reads titles and snippets, which is all the picking needs.
    """

    name = "tavily"
    cost_per_query = 1

    def __init__(self, api_key: str | None = None, timeout: float = TAVILY_TIMEOUT_SECONDS) -> None:
        self._key = (
            api_key if api_key is not None else get_settings().tavily_api_key.get_secret_value()
        )
        self.timeout = timeout

    @property
    def configured(self) -> bool:
        return bool(self._key)

    def search(
        self, query: str, *, max_results: int = 8, country: str | None = None
    ) -> list[SearchHit]:
        if not self.configured:
            raise SearchError("TAVILY_API_KEY is not set")
        body: dict = {
            "query": query[:400],
            "search_depth": "basic",
            "topic": "general",
            "max_results": max(1, min(int(max_results), 20)),
            "include_answer": False,
            "include_raw_content": False,
            "include_images": False,
        }
        if country:
            body["country"] = country.lower()
        try:
            response = httpx.post(
                TAVILY_URL,
                json=body,
                headers={"Authorization": f"Bearer {self._key}"},
                timeout=self.timeout,
            )
        except httpx.HTTPError as exc:
            raise SearchError(f"search request failed: {type(exc).__name__}") from exc
        if response.status_code == 429:
            raise SearchError("search provider is rate limiting")
        if response.status_code in (432, 433):
            raise SearchError("search provider plan limit reached")
        if response.status_code != 200:
            raise SearchError(f"search provider answered HTTP {response.status_code}")
        try:
            payload = response.json()
        except ValueError as exc:
            raise SearchError("search provider answered with something other than JSON") from exc
        return parse_tavily(payload)


def parse_tavily(payload: dict | None) -> list[SearchHit]:
    """The `results` of a Tavily answer as hits. Anything without a usable
    URL and title is dropped; a URL seen twice is kept once."""
    if not isinstance(payload, dict):
        return []
    hits: list[SearchHit] = []
    seen: set[str] = set()
    for raw in payload.get("results") or []:
        if not isinstance(raw, dict):
            continue
        url = str(raw.get("url") or "").strip()
        title = " ".join(str(raw.get("title") or "").split())
        if not url.startswith("http") or not title or url in seen:
            continue
        seen.add(url)
        hits.append(
            SearchHit(
                title=title[:300],
                url=url[:1000],
                snippet=" ".join(str(raw.get("content") or "").split())[:800],
                published_at=_published(raw.get("published_date")),
            )
        )
    return hits


def _published(value) -> dt.datetime | None:
    """Tavily's `published_date` is RFC 2822 ("Tue, 11 Mar 2025 17:00:00 GMT")
    when present. Anything else is None."""
    if not value or not isinstance(value, str):
        return None
    from email.utils import parsedate_to_datetime

    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt.UTC)


def get_provider() -> SearchProvider | None:
    """The configured provider, or None -- in which case discovery does not
    search, and says nothing about it except in the admin ledger."""
    provider = TavilyProvider()
    return provider if provider.configured else None


# -- the budget --------------------------------------------------------------------


def period_for(when: dt.datetime | None = None) -> str:
    """The month a credit belongs to, as Tavily counts it: calendar months,
    reset on the first. UTC, which is what the provider's day is."""
    now = when or dt.datetime.now(dt.UTC)
    return now.strftime("%Y-%m")


@dataclass
class Budget:
    """What is left this month, for one reader and for everyone."""

    period: str
    provider: str
    global_used: int
    global_limit: int
    user_used: int
    user_limit: int

    @property
    def global_left(self) -> int:
        return max(0, self.global_limit - self.global_used)

    @property
    def user_left(self) -> int:
        return max(0, self.user_limit - self.user_used)

    def allows(self, credits: int) -> bool:
        return credits <= self.global_left and credits <= self.user_left

    @property
    def exhausted_by(self) -> str | None:
        """Which ceiling was hit, in words, or None."""
        if self.global_left <= 0:
            return "the monthly search allowance for everyone is spent"
        if self.user_left <= 0:
            return "this account's monthly search allowance is spent"
        return None


def budget_for(db: Session, user_id: int, provider: str, when: dt.datetime | None = None) -> Budget:
    from app.models.monitoring import SearchCredit

    settings = get_settings()
    period = period_for(when)
    global_used = int(
        db.scalar(
            select(func.coalesce(func.sum(SearchCredit.used), 0)).where(
                SearchCredit.provider == provider, SearchCredit.period == period
            )
        )
        or 0
    )
    user_used = int(
        db.scalar(
            select(func.coalesce(func.sum(SearchCredit.used), 0)).where(
                SearchCredit.provider == provider,
                SearchCredit.period == period,
                SearchCredit.user_id == user_id,
            )
        )
        or 0
    )
    return Budget(
        period=period,
        provider=provider,
        global_used=global_used,
        global_limit=settings.search_monthly_credits,
        user_used=user_used,
        user_limit=settings.search_monthly_credits_per_user,
    )


def charge(db: Session, user_id: int, provider: str, credits: int, when: dt.datetime | None = None) -> None:
    """Record credits spent. One row per (provider, month, reader), summed
    for the global figure; the row is created on first use."""
    from app.models.monitoring import SearchCredit

    period = period_for(when)
    row = db.scalars(
        select(SearchCredit).where(
            SearchCredit.provider == provider,
            SearchCredit.period == period,
            SearchCredit.user_id == user_id,
        )
    ).first()
    if row is None:
        row = SearchCredit(provider=provider, period=period, user_id=user_id, used=0)
        db.add(row)
    row.used = int(row.used or 0) + int(credits)
    db.flush()


def ledger(db: Session, when: dt.datetime | None = None) -> dict:
    """This month's spend for the admin page, provider or not."""
    from app.models.monitoring import SearchCredit

    settings = get_settings()
    provider = get_provider()
    period = period_for(when)
    used = int(
        db.scalar(
            select(func.coalesce(func.sum(SearchCredit.used), 0)).where(
                SearchCredit.period == period
            )
        )
        or 0
    )
    readers = int(
        db.scalar(
            select(func.count(func.distinct(SearchCredit.user_id))).where(
                SearchCredit.period == period
            )
        )
        or 0
    )
    return {
        "configured": provider is not None,
        "provider": provider.name if provider else None,
        "period": period,
        "used": used,
        "limit": settings.search_monthly_credits,
        "per_user_limit": settings.search_monthly_credits_per_user,
        "readers": readers,
        "exhausted": used >= settings.search_monthly_credits,
    }

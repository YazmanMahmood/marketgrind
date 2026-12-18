"""Finding a small business's competitors on the web, with evidence.

The corpus path in `discovery.py` proposes companies our own articles have
named. For a courier with six vans, a tailor's supplier or a Faisalabad
sizing mill, that register is usually empty, and the fallback -- the
model's recall -- produces names nobody can check. This module is the
middle step: ask the web, let the model choose only from what came back,
and believe a company only once its own homepage says its name.

The flow, each step a function so each has a test:

  1. `build_queries`: three to six searches written from the profile
     (industry, products, customers, city, country) by Groq, cached per
     profile so a reader opening the page twice is charged once.
  2. `run_searches`: the provider, under the monthly budget. Stops the
     moment the budget is spent and says so.
  3. `pick`: the model chooses companies *from the numbered results* --
     index, name, relationship, type, confidence, reason. A pick whose name
     is not in the text of the result it points at is dropped: the model
     may not add a name, only recognise one.
  4. `verify_homepage`: the result's site is fetched politely and accepted
     only if the company's name (or an alias) is in its title or body.
     The URL that answered is the evidence URL.
  5. The survivors become `Suggestion`s at evidence level VERIFIED, with
     the website and the evidence URL set. `discovery.store` refuses a
     VERIFIED suggestion with no evidence URL, so the rule holds even if a
     caller is careless.

Nothing from the search response is stored. The suggestion carries our own
record: a name, the homepage we fetched, the page that proved it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy.orm import Session

from app.analysis.charter import system_prompt
from app.competitors.discovery import (
    MAX_TOKENS,
    WANTED,
    Suggestion,
    _known_names,
    _profile_brief,
    _scale_of,
)
from app.logging import get_logger
from app.models.enums import (
    CompanyRelationship,
    CompetitorType,
    EvidenceLevel,
    LlmPurpose,
)
from app.models.user import User
from app.sources import websearch
from app.sources.normalize import normalize_company

log = get_logger("competitors")

#: How many searches one discovery may run, and how many results each asks.
MIN_QUERIES = 3
MAX_QUERIES = 6
RESULTS_PER_QUERY = 8
#: Pages fetched to verify picks. Each is one polite request to a stranger.
MAX_VERIFICATIONS = 10
#: How much of a homepage is read for the name check.
PAGE_READ_CHARS = 200_000

QUERIES_TASK = """Your task: write web searches that would find the companies a small business competes with, buys from, or sells to.

Rules:
- Write between 3 and 6 searches. Each is a short phrase a person would type into a search engine, naming the product or service, the kind of company, and the city or country.
- Searches must be about finding other companies, not about the business itself. Never include the business's own name.
- Prefer searches for companies of about the same size and in the same cities. One search may look for the market leaders for context.
- Plain text, no quotes, no operators.

Return JSON exactly:
{"queries": ["...", "..."]}"""

PICK_TASK = """Your task: from the numbered web search results, pick the companies the business below should watch, and say what each is to it.

The results are evidence; your own knowledge of these companies is not.

Rules for this task specifically:
- Choose only from the numbered results. "index" is the result's number. Return nothing you cannot number.
- "name" is the company's name exactly as it appears in that result's title or text. Do not add, complete or correct a name.
- Skip directories, marketplaces, news sites, job boards and government pages: a result must be the company's own site or a page clearly about one company.
- "relationship" is what they are to this business: direct (same product, same market), indirect (adjacent product, overlapping customer), supplier, customer, or dependency (a company the business relies on that is neither).
- "confidence" is 0 to 1: how well they overlap on sector, product, geography and customer. Not a probability that the company exists.
- "reason" is one short sentence resting on what the result shows. Never a claim about size, revenue, market share or recent activity.
- A short list is a correct answer. An empty list is a correct answer.

Return JSON exactly:
{"picks": [{"index": 1, "name": "...", "relationship": "direct|indirect|supplier|customer|dependency", "confidence": 0.0, "reason": "..."}]}"""


@dataclass
class Pick:
    """One company the model chose from the results, before verification."""

    index: int
    name: str
    relationship: CompanyRelationship
    competitor_type: CompetitorType
    confidence: float | None
    reason: str
    hit: websearch.SearchHit


@dataclass
class Outcome:
    """What one search-backed discovery did, for the caller and the log."""

    queries: list[str] = field(default_factory=list)
    hits: int = 0
    picks: int = 0
    verified: list[Suggestion] = field(default_factory=list)
    #: Why nothing (or less) was searched, in a sentence a page can show.
    limitation: str | None = None
    credits_spent: int = 0


# -- 1. queries ---------------------------------------------------------------------


def parse_queries(payload: dict | None) -> list[str]:
    if not isinstance(payload, dict):
        return []
    out: list[str] = []
    for raw in payload.get("queries") or []:
        text = " ".join(str(raw or "").replace('"', " ").split())
        if 6 <= len(text) <= 120 and text.lower() not in {q.lower() for q in out}:
            out.append(text)
    return out[:MAX_QUERIES]


def build_queries(db: Session, user: User, client=None) -> list[str]:
    """Three to six searches from the profile, by Groq, cached per profile.

    Routed as `competitor_discovery`, which carries the reader's business
    data and therefore stays on Groq on the free Gemini tier.
    """
    from app.analysis import llm

    brief = _profile_brief(user)
    prompt = f"The business:\n\n{brief}\n\nWrite the searches."

    def ask():
        if client is not None:
            answer = client.complete(
                system=system_prompt(QUERIES_TASK), user=prompt,
                purpose=LlmPurpose.ANALYSIS, max_tokens=600,
            )
        else:
            answer = llm.complete(
                "competitor_discovery", system=system_prompt(QUERIES_TASK), user=prompt,
                purpose=LlmPurpose.ANALYSIS, max_tokens=600,
                country=llm.country_of(user),
            )
        db.add_all(answer.log_rows())
        return answer

    if client is not None:
        result = ask()
        data = result.data if result.ok else None
    else:
        data = llm.cached(
            db, user.id, "competitor_discovery",
            llm.prompt_key("competitor_discovery", "queries", brief),
            ask,
        )
    queries = parse_queries(data)
    # The business's own name is never a search term: the rule is in the
    # prompt and enforced here, because a search for themselves returns
    # themselves.
    own = (getattr(user, "company_name", "") or "").strip().lower()
    if own:
        queries = [q for q in queries if own not in q.lower()]
    return queries


# -- 2. searching under the budget --------------------------------------------------


def run_searches(
    db: Session, user: User, queries: list[str], provider: websearch.SearchProvider,
    *, country: str | None = None,
) -> tuple[list[websearch.SearchHit], int, str | None]:
    """Every query the budget allows, de-duplicated by URL.

    Returns the hits, the credits spent, and a limitation sentence when
    the budget stopped the run early (or before it began).
    """
    hits: list[websearch.SearchHit] = []
    seen: set[str] = set()
    spent = 0
    limitation: str | None = None
    for query in queries[:MAX_QUERIES]:
        budget = websearch.budget_for(db, user.id, provider.name)
        if not budget.allows(provider.cost_per_query):
            limitation = (
                f"Searching stopped: {budget.exhausted_by}. "
                "It resets on the first of the month."
            )
            break
        try:
            found = provider.search(query, max_results=RESULTS_PER_QUERY, country=country)
        except websearch.SearchError as exc:
            log.warning("web search failed", extra={"user_id": user.id, "detail": str(exc)[:160]})
            limitation = f"The web search did not answer: {exc}."
            break
        # Charged whether or not anything came back: the provider counted it.
        websearch.charge(db, user.id, provider.name, provider.cost_per_query)
        spent += provider.cost_per_query
        for hit in found:
            if hit.url not in seen:
                seen.add(hit.url)
                hits.append(hit)
    return hits, spent, limitation


# -- 3. choosing from the results ---------------------------------------------------


def describe_hits(hits: list[websearch.SearchHit]) -> str:
    lines = []
    for index, hit in enumerate(hits, start=1):
        lines.append(f"[{index}] {hit.title}\n    {hit.url}\n    {hit.snippet[:300]}")
    return "\n".join(lines)


_RELATIONSHIPS: dict[str, tuple[CompanyRelationship, CompetitorType]] = {
    "direct": (CompanyRelationship.COMPETITOR, CompetitorType.DIRECT),
    "indirect": (CompanyRelationship.COMPETITOR, CompetitorType.INDIRECT),
    "competitor": (CompanyRelationship.COMPETITOR, CompetitorType.UNKNOWN),
    "supplier": (CompanyRelationship.SUPPLIER, CompetitorType.UNKNOWN),
    "customer": (CompanyRelationship.CUSTOMER, CompetitorType.UNKNOWN),
    "dependency": (CompanyRelationship.OTHER, CompetitorType.UNKNOWN),
}


def name_in_text(name: str, text: str) -> bool:
    """Whether a company name appears in some text, after both are
    normalised the way company names are everywhere else here."""
    key = normalize_company(name)
    if not key:
        return False
    haystack = normalize_company(text) if text else ""
    return key in haystack


def parse_picks(payload: dict | None, hits: list[websearch.SearchHit]) -> list[Pick]:
    """The model's picks, held to the results.

    An index outside the list is dropped. A name that is not in the text of
    the result it points at is dropped: that is the whole guarantee -- the
    model recognises names, it does not supply them.
    """
    if not isinstance(payload, dict):
        return []
    out: list[Pick] = []
    seen_hits: set[int] = set()
    seen_names: set[str] = set()
    for raw in payload.get("picks") or []:
        if not isinstance(raw, dict):
            continue
        try:
            index = int(raw.get("index"))
        except (TypeError, ValueError):
            continue
        if index < 1 or index > len(hits) or index in seen_hits:
            continue
        hit = hits[index - 1]
        name = " ".join(str(raw.get("name") or "").split())
        if len(name) < 3 or len(name) > 200:
            continue
        if not name_in_text(name, f"{hit.title} {hit.snippet}"):
            continue
        key = normalize_company(name)
        if key in seen_names:
            continue
        relationship, competitor_type = _RELATIONSHIPS.get(
            str(raw.get("relationship") or "").strip().lower(),
            (CompanyRelationship.COMPETITOR, CompetitorType.UNKNOWN),
        )
        try:
            confidence = max(0.0, min(1.0, float(raw.get("confidence"))))
        except (TypeError, ValueError):
            confidence = None
        seen_hits.add(index)
        seen_names.add(key)
        out.append(
            Pick(
                index=index, name=name, relationship=relationship,
                competitor_type=competitor_type, confidence=confidence,
                reason=str(raw.get("reason") or "").strip()[:300], hit=hit,
            )
        )
    return out


def pick(db: Session, user: User, hits: list[websearch.SearchHit], client=None) -> list[Pick]:
    """Ask which results are companies worth watching. Index-only."""
    from app.analysis import llm

    if not hits:
        return []
    prompt = (
        f"The business:\n\n{_profile_brief(user)}\n\n"
        f"Web search results:\n{describe_hits(hits)}\n\n"
        f"Choose at most {WANTED}."
    )

    def ask():
        if client is not None:
            answer = client.complete(
                system=system_prompt(PICK_TASK), user=prompt,
                purpose=LlmPurpose.ANALYSIS, max_tokens=MAX_TOKENS,
            )
        else:
            answer = llm.complete(
                "competitor_discovery", system=system_prompt(PICK_TASK), user=prompt,
                purpose=LlmPurpose.ANALYSIS, max_tokens=MAX_TOKENS,
            )
        db.add_all(answer.log_rows())
        return answer

    if client is not None:
        result = ask()
        data = result.data if result.ok else None
    else:
        data = llm.cached(
            db, user.id, "competitor_discovery",
            llm.prompt_key("competitor_discovery", "pick", prompt),
            ask,
        )
    return parse_picks(data, hits)


# -- 4. the homepage must say the name ---------------------------------------------


def homepage_of(url: str) -> str:
    """The site a result lives on: scheme and host, nothing else."""
    parts = urlsplit(url)
    if not parts.scheme or not parts.netloc:
        return ""
    return urlunsplit((parts.scheme, parts.netloc.lower(), "/", "", ""))


_TAG = re.compile(r"<[^>]+>")
_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_SCRIPT = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)


def page_title_and_text(html: str) -> tuple[str, str]:
    """The title and the visible text of a page, roughly. Enough for a
    name check; nothing here is shown to anyone."""
    html = html[:PAGE_READ_CHARS]
    match = _TITLE.search(html)
    title = " ".join(_TAG.sub(" ", match.group(1)).split()) if match else ""
    body = _TAG.sub(" ", _SCRIPT.sub(" ", html))
    return title, " ".join(body.split())


@dataclass(frozen=True)
class Verification:
    ok: bool
    url: str = ""
    title: str = ""
    reason: str = ""


def verify_homepage(web, url: str, names: list[str]) -> Verification:
    """Fetch the site and accept it only if it names the company.

    A 200 proves a site exists; the name in its title or body is what
    proves it is this company's. The URL that answered (after redirects)
    is what the suggestion will cite.
    """
    if not url:
        return Verification(ok=False, reason="no site")
    try:
        result = web.get(url, max_retries=0)
    except Exception as exc:  # noqa: BLE001 -- a stranger's server; never raise
        return Verification(ok=False, url=url, reason=f"fetch failed: {type(exc).__name__}")
    if not getattr(result, "ok", False) or getattr(result, "status", None) != 200:
        return Verification(ok=False, url=url, reason=f"site answered {getattr(result, 'status', None)}")
    title, text = page_title_and_text(getattr(result, "text", "") or "")
    for name in names:
        if name and (name_in_text(name, title) or name_in_text(name, text)):
            return Verification(ok=True, url=getattr(result, "url", url) or url, title=title[:300])
    return Verification(ok=False, url=url, reason="the page does not name the company")


# -- 5. the whole thing ------------------------------------------------------------


def discover(
    db: Session, user: User, provider: websearch.SearchProvider | None = None,
    *, client=None, web=None,
) -> Outcome:
    """Search, pick, verify. Returns VERIFIED suggestions and what happened.

    `provider` None means "the configured one"; with none configured the
    outcome is empty with a limitation, and the caller falls back.
    """
    outcome = Outcome()
    provider = provider or websearch.get_provider()
    if provider is None:
        outcome.limitation = "No web search provider is configured."
        return outcome

    outcome.queries = build_queries(db, user, client)
    if len(outcome.queries) < MIN_QUERIES:
        outcome.limitation = "The profile gave too little to search on."
        return outcome

    country = _country_name(user)
    hits, spent, limitation = run_searches(db, user, outcome.queries, provider, country=country)
    outcome.hits = len(hits)
    outcome.credits_spent = spent
    outcome.limitation = limitation
    if not hits:
        if not outcome.limitation:
            outcome.limitation = "The web search found nothing to choose from."
        return outcome

    picks = pick(db, user, hits, client)
    known = _known_names(db, user)
    picks = [p for p in picks if normalize_company(p.name) not in known]
    outcome.picks = len(picks)

    if web is None:
        from app.sources.http import PoliteClient

        web = PoliteClient()
        own_web = True
    else:
        own_web = False
    try:
        for candidate in picks[:MAX_VERIFICATIONS]:
            site = homepage_of(candidate.hit.url)
            proof = verify_homepage(web, site, [candidate.name])
            if not proof.ok:
                log.info(
                    "search candidate rejected",
                    extra={"user_id": user.id, "company": candidate.name, "detail": proof.reason},
                )
                continue
            outcome.verified.append(
                Suggestion(
                    name=candidate.name,
                    relationship=candidate.relationship,
                    competitor_type=candidate.competitor_type,
                    reason=candidate.reason,
                    scale=_scale_of(None),
                    website=site,
                    confidence=candidate.confidence,
                    evidence_level=EvidenceLevel.VERIFIED,
                    # The page that proved it, and its title, in the fields
                    # `store` writes to evidence_url / evidence_snippet.
                    article_url=proof.url,
                    article_title=proof.title or site,
                    source_name=provider.name,
                )
            )
    finally:
        if own_web:
            web.close()

    log.info(
        "search discovery finished",
        extra={
            "user_id": user.id, "queries": len(outcome.queries), "hits": outcome.hits,
            "picks": outcome.picks, "verified": len(outcome.verified),
            "credits": outcome.credits_spent,
        },
    )
    return outcome


def _country_name(user: User) -> str | None:
    """The reader's market, in the words the provider's `country` takes."""
    from app.countries import by_code

    profile = getattr(user, "profile", None)
    code = getattr(profile, "country", None) if profile is not None else None
    if not code:
        return None
    try:
        return by_code(code).name.lower()
    except Exception:  # noqa: BLE001 -- an unknown code is simply no boost
        return None

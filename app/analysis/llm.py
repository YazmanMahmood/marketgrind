"""Which model answers which question, and when we do not ask at all.

The product runs on two models and the split is not arbitrary.

**Groq handles the pipeline.** Every per-article call -- analysis,
translation -- goes to Groq, because the collector processes a hundred
articles in a run and latency per article is the whole cost. It is the
default, and it is what runs when nothing else is configured.

**Gemini handles judgement.** Building a business profile out of what
somebody wrote about their company, and deciding whether a company named in
an article is really their competitor, are one-off, user-triggered and
reasoning-heavy. A reader waits three seconds once rather than a worker
waiting three seconds a hundred times, and the answer shapes what they are
shown for months afterwards.

**Neither is asked twice for the same thing.** `cached()` keys on the task
and a hash of the exact prompt. A business profile that has not changed does
not get rebuilt because somebody reloaded the page, and a competitor
assessment is not repurchased every time the list is opened. The cache lives
in the database, is scoped to the user whose data produced it, and expires --
a judgement about a market six months stale is worse than no judgement.

Choosing a provider never changes what a caller does with the answer. Both
clients return an `LlmResult`, both get logged to `llm_call_log`, and the
`model` column says which one answered, so the admin portal's cost and
latency figures split by provider without any further work.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.analysis.groq_client import LlmResult
from app.config import get_settings
from app.logging import get_logger
from app.models.enums import LlmPurpose

log = get_logger("llm")

#: The tasks Gemini answers when it is configured. Everything else is Groq.
#: Named by task rather than by `LlmPurpose`, because purpose is what the
#: admin page groups cost by and several tasks share one.
#:
#: The brief's §8 assigns Gemini seven kinds of work. Two of them have no
#: code yet -- social media intelligence analysis, market research -- and
#: a task name with no caller is a claim the product does
#: not support, so those are named here in prose and added when they are
#: built. What is listed below is what exists:
#:
#:   business_profile           reading a business back to its owner
#:   competitor_classification  whether a company is really a competitor
#:   competitor_discovery       which companies a business should watch
#:   assistant_answer           answering a question about their own position
#:   social_intelligence        what a competitor said about itself
#:
#: What deliberately stays on Groq is everything per-article: analysis,
#: translation, entity extraction, and reading a development out of one
#: story. §8 assigns those to Groq, and they are the calls the collector
#: makes a hundred times in a run, where latency per article is the whole
#: cost.
#:
#: `social_intelligence` looks per-item and is not. It reads one competitor's
#: whole recent output in a single call, because a campaign is three uploads
#: in a fortnight and a model shown each upload alone cannot see one -- so it
#: runs once per competitor rather than once per post, and the work is
#: judgement rather than extraction: telling an announcement from an
#: advertisement in a company's own promotional writing.
DEEP_TASKS = frozenset(
    {
        "business_profile",
        "competitor_classification",
        "competitor_discovery",
        "assistant_answer",
        "social_intelligence",
        "competitive_analysis",
        "market_analysis",
    }
)

#: The deep tasks whose prompt carries a reader's own business data: their
#: description of themselves, their question, the companies they watch,
#: their cost split, their matches. On Gemini's unpaid tier Google may use
#: prompts and outputs to improve its products and human reviewers may read
#: them (https://ai.google.dev/gemini-api/terms), so these go to Groq unless
#: GEMINI_TIER says the key is on a billed project. What is left for Gemini
#: on the free tier is `social_intelligence`, whose prompt is a competitor's
#: public posts and nothing of the reader's; `app/social/analyse.py` reads
#: no profile field.
BUSINESS_DATA_TASKS = frozenset(
    {
        "business_profile",  # the owner's own description, in their words
        "assistant_answer",  # the owner's question plus their profile
        "competitor_discovery",  # profile, cities, headcount, what they buy
        "competitor_classification",  # the same profile, with candidate names
        "competitive_analysis",  # profile plus their watchlist's record
        "market_analysis",  # profile plus their own matches and bands
    }
)
assert BUSINESS_DATA_TASKS <= DEEP_TASKS

#: One line per deep task for the admin page: why it goes where it goes.
ROUTING_REASONS: dict[str, str] = {
    "business_profile": "the owner's own description of the business",
    "assistant_answer": "the owner's question, answered against their profile",
    "competitor_discovery": "the profile, cities and purchases are in the prompt",
    "competitor_classification": "the profile is in the prompt beside the names",
    "competitive_analysis": "the profile and the reader's own watchlist record",
    "market_analysis": "the profile and the reader's own matches and cost bands",
    "social_intelligence": "a competitor's public posts; nothing of the reader's",
}

#: How long a cached judgement stays usable. Long enough that reloading a
#: page is free; short enough that a view of a market cannot quietly go a
#: season out of date.
CACHE_TTL = dt.timedelta(days=14)


class Completer(Protocol):
    """What both clients offer. The only thing a caller needs."""

    model: str

    @property
    def configured(self) -> bool: ...

    def complete(
        self,
        system: str,
        user: str,
        purpose: LlmPurpose,
        *,
        json_object: bool = True,
        temperature: float = 0.1,
        max_tokens: int = 1600,
    ) -> LlmResult: ...


def country_of(user) -> str | None:
    """The market a reader's business is in, for the region rule below."""
    profile = getattr(user, "profile", None)
    return getattr(profile, "country", None) if profile is not None else None


def gemini_allowed(task: str, country: str | None = None) -> bool:
    """Whether this task may be sent to Gemini on the configured tier.

    On the paid tier, every deep task. On the free tier, only those whose
    prompt holds nothing of the reader's -- see `BUSINESS_DATA_TASKS` --
    and never for a business in the EEA, Switzerland or the UK, where
    Google's terms allow only the paid tier for an application used there
    (`countries.PAID_GEMINI_ONLY`). A task not in `DEEP_TASKS` is never
    Gemini's in the first place, except through `rescue_rate_limited`,
    whose one caller is per-article analysis of published text.
    """
    if task not in DEEP_TASKS:
        return False
    paid = get_settings().gemini_tier == "paid"
    if task in BUSINESS_DATA_TASKS and not paid:
        return False
    if country and not paid:
        from app import countries

        if not countries.gemini_free_tier_allowed(country):
            return False
    return True


def provider_for(task: str, country: str | None = None) -> str:
    """"gemini" or "groq", and why, for the admin page. Does not build a
    client: the answer here is the rule, not whether a key is set."""
    if task not in DEEP_TASKS:
        return "groq"
    return "gemini" if gemini_allowed(task, country) else "groq"


def client_for(task: str, country: str | None = None) -> Completer:
    """The model that should answer this task, for a business in `country`.

    Checks the tier before the key: a deep task that carries business data
    stays on Groq on the free tier whether or not Gemini is configured, and
    so does any task for a business where the free tier may not be used.

    Falls back to Groq whenever Gemini is not configured, so a deployment
    without a Gemini key is a slightly less capable product rather than a
    broken one.
    """
    from app.analysis.groq_client import get_client

    if task in DEEP_TASKS and gemini_allowed(task, country):
        from app.analysis.gemini_client import GeminiClient

        gemini = GeminiClient()
        if gemini.configured:
            return gemini
        log.debug("gemini not configured, using groq", extra={"task": task})

    # The shared client, so the pace gate and the model switch are one per
    # process. A client per call also left an SDK connection pool per call.
    return get_client()


def complete(
    task: str,
    system: str,
    user: str,
    purpose: LlmPurpose,
    *,
    json_object: bool = True,
    temperature: float = 0.1,
    max_tokens: int = 1600,
    allow_fallback: bool = True,
    country: str | None = None,
) -> LlmResult:
    """Answer one task with whichever model should answer it.

    On a Gemini failure this retries once on Groq, when `allow_fallback`. A
    competitor assessment that cannot be made because one provider is down is
    a worse outcome than one made by the faster model, and both results are
    logged, so the admin page shows the fallback happening rather than hiding
    it. `country` is the reader's market, for the region rule in
    `gemini_allowed`; a call with no reader behind it passes none.
    """
    chosen = client_for(task, country)
    result = chosen.complete(
        system, user, purpose,
        json_object=json_object, temperature=temperature, max_tokens=max_tokens,
    )
    if result.ok or not allow_fallback or task not in DEEP_TASKS:
        return result

    from app.analysis.groq_client import GroqClient, get_client

    if isinstance(chosen, GroqClient):
        return result

    log.warning(
        "falling back to groq",
        extra={"task": task, "error": result.error, "model": chosen.model},
    )
    fallback = get_client()
    if not fallback.configured:
        return result
    answer = fallback.complete(
        system, user, purpose,
        json_object=json_object, temperature=temperature, max_tokens=max_tokens,
    )
    answer.preceded_by = result
    return answer


def rescue_rate_limited(
    result: "LlmResult",
    system: str,
    user: str,
    purpose: LlmPurpose,
    *,
    json_object: bool = True,
    temperature: float = 0.1,
    max_tokens: int = 1600,
) -> "LlmResult":
    """The reverse fallback: a per-article call Groq refused for rate,
    answered by Gemini instead.

    Groq's free tier allows 8,000 tokens a minute, and an article with its
    body is about 3,000, so a collection pass of 170 articles analyses at
    two a minute and the sector news a reader signed up for sits pending
    for hours. Gemini's limit is not the same limit. When Groq answers 429
    and Gemini is configured, the same question goes there; the answer
    carries the refused attempt so both reach the call log. Any other
    failure is left alone: a reply Groq could not parse is not something
    a second provider fixes.

    The tier rule in `gemini_allowed` does not apply here, and that is not
    an oversight: the one caller is `app/analysis/pipeline.py`, whose prompt
    is a published article and the shared charter -- nothing a reader gave
    us. `tests/test_llm_routing.py` holds it to one caller.
    """
    if result.ok or not result.rate_limited:
        return result
    from app.analysis.gemini_client import GeminiClient

    gemini = GeminiClient()
    if not gemini.configured:
        return result
    log.info("groq rate limited, asking gemini", extra={"purpose": str(purpose)})
    answer = gemini.complete(
        system, user, purpose,
        json_object=json_object, temperature=temperature, max_tokens=max_tokens,
    )
    answer.preceded_by = result
    return answer


# -- not asking twice --------------------------------------------------------


def prompt_key(task: str, *parts: str) -> str:
    """A stable key for one question.

    Hashed rather than stored verbatim: a prompt carries a business's own
    description of itself, and there is no reason for a cache table to hold a
    second copy of it.
    """
    digest = hashlib.sha256()
    digest.update(task.encode("utf-8"))
    for part in parts:
        digest.update(b"\x00")
        digest.update((part or "").encode("utf-8"))
    return digest.hexdigest()


def cached(
    db: Session,
    user_id: int,
    task: str,
    key: str,
    build: Any,
    ttl: dt.timedelta = CACHE_TTL,
) -> dict[str, Any] | None:
    """Return a stored answer for this exact question, or make and store one.

    Scoped to `user_id`, always. A cache shared across tenants would be the
    one place in the application where one business's analysis could reach
    another's screen, and the saving is not worth that.

    `build` is called only on a miss, and only its parsed data is stored. A
    failed call is not cached: a model that was rate-limited for a second
    should not make a business wait a fortnight to be asked again.
    """
    from app.models.monitoring import LlmCache

    def lookup():
        return db.scalars(
            select(LlmCache).where(
                LlmCache.user_id == user_id,
                LlmCache.task == task,
                LlmCache.prompt_key == key,
            )
        ).first()

    now = dt.datetime.now(dt.UTC)
    row = lookup()

    if row is not None and row.expires_at > now:
        log.debug("llm cache hit", extra={"task": task, "user_id": user_id})
        return json.loads(row.payload)

    result = build()
    if result is None or not getattr(result, "ok", False) or not result.data:
        return None

    payload = json.dumps(result.data)
    if row is None:
        row = LlmCache(user_id=user_id, task=task, prompt_key=key)
        db.add(row)
    row.payload = payload
    row.model = result.model
    row.expires_at = now + ttl
    try:
        db.commit()
    except IntegrityError:
        # The same question asked twice at once -- a double-click on "build
        # my profile" -- and both missed the cache. The other request's row
        # landed first and the unique index refused ours. Its answer is as
        # good as the one we just paid for, and handing both callers the same
        # one is better than a 500 on the second click.
        db.rollback()
        log.debug("llm cache raced, using the other answer", extra={"task": task})
        stored = lookup()
        if stored is not None:
            return json.loads(stored.payload)
    return result.data


def invalidate(db: Session, user_id: int, task: str | None = None) -> int:
    """Forget what we decided for this business.

    Called when the thing the judgement was made from changes -- they rewrote
    their profile, or confirmed a competitor we had only suggested. Returns
    how many answers were dropped.
    """
    from app.models.monitoring import LlmCache

    query = select(LlmCache).where(LlmCache.user_id == user_id)
    if task is not None:
        query = query.where(LlmCache.task == task)

    rows = list(db.scalars(query))
    for row in rows:
        db.delete(row)
    if rows:
        db.commit()
    return len(rows)


def describe() -> dict[str, Any]:
    """Which providers this deployment has, for the admin page and the CLI."""
    from app.analysis.gemini_client import GeminiClient
    from app.analysis.groq_client import get_client

    settings = get_settings()
    groq = get_client()
    gemini = GeminiClient()
    routing = []
    for task in sorted(DEEP_TASKS):
        rule = provider_for(task)
        # The rule says Gemini; the key decides whether that happens.
        actual = rule if rule == "groq" or gemini.configured else "groq (no gemini key)"
        routing.append({
            "task": task,
            "provider": actual,
            "business_data": task in BUSINESS_DATA_TASKS,
            "reason": ROUTING_REASONS.get(task, ""),
        })
    return {
        "groq": {"configured": groq.configured, "model": settings.groq_model},
        "gemini": {
            "configured": gemini.configured,
            "model": settings.gemini_model,
            "tier": settings.gemini_tier,
        },
        "deep_tasks": sorted(DEEP_TASKS),
        "deep_task_provider": "gemini" if gemini.configured else "groq (no gemini key)",
        "routing": routing,
    }

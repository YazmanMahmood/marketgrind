"""Reading a business back to itself, and waiting to be corrected.

What this service does: takes the answers somebody gave at registration and
produces a plain-language reading of their business -- what it depends on,
what it buys, what is worth watching, and the risks and opportunities that
follow. The brief calls it the Business Profiler.

**What it is not allowed to do.** It is not allowed to decide anything. The
brief is explicit: *show the generated profile to the user for review and
correction; do not silently assume AI-generated information is correct.* So
the output of this file reaches a `business_briefs` row and stops there.
Matching reads `business_profiles.monitoring_keywords` and `main_materials` --
columns a person owns -- and a brief's suggestions reach those only when
somebody presses Accept.

That is why an unreviewed brief that is wrong costs the reader nothing. It is
a draft shown with its working, not a decision taken on their behalf.

**Why it is allowed to reason without evidence here, when nothing else is.**
Everywhere else in this system a claim needs a source, because everywhere else
the claim is about the world: a price, a contract, a company. Here the claims
are about the business the user has just described, and the user is the
source. "You depend on diesel" is a reading of their own answers, and the
person best placed to correct it is reading the page.

Risks and opportunities are the one soft output, and they are labelled as our
reading wherever they appear. They are reasoning about a business, not
assertions about events.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.charter import VERSION as CHARTER_VERSION
from app.analysis.charter import system_prompt
from app.analysis.groq_client import GroqClient, GroqNotConfigured
from app.business.industries import industry_by_slug
from app.logging import get_logger
from app.models.enums import LlmPurpose
from app.models.user import BusinessBrief, User

log = get_logger("profiler")

MAX_TOKENS = 2200

#: Caps. A model that returns forty keywords has misunderstood the question,
#: and a list that long is one nobody will read, let alone review.
MAX_ITEMS = 10
MAX_NARRATIVE = 8

TASK = """Your task: read the business described below back to its owner.

You are summarising what they told you, not researching them. Every statement \
must follow from their own answers. If they did not say something, do not \
supply it.

Rules for this task specifically:
- "summary" is two or three sentences in plain English, addressed to the \
owner as "you". No marketing language.
- "dependencies" are the things this business's costs or operations rest on, \
in their own terms: what they buy, what they burn, what they ship on.
- "commodities" are specific tradeable inputs whose price would reach them. \
Lowercase, one or two words each, the words a newspaper would use.
- "keywords" are terms worth watching in Pakistani business news for this \
business specifically. Not generic words like "business" or "economy".
- "risks" and "opportunities" are your reading of their situation, two to \
four each. Each needs a short "title" and a "why" of one sentence tying it to \
something they actually told you. No generic advice.
- Do not state their revenue, size or market position. Do not name companies.
- If the description is too thin to say something useful, return fewer items. \
A short honest brief is better than a padded one.

Return JSON exactly:
{"summary": "...", "sub_industry": "...", "business_model": "...",
 "dependencies": ["..."], "commodities": ["..."], "keywords": ["..."],
 "risks": [{"title": "...", "why": "..."}],
 "opportunities": [{"title": "...", "why": "..."}]}"""


@dataclass
class Brief:
    """A generated reading, before it is written down."""

    summary: str = ""
    sub_industry: str = ""
    business_model: str = ""
    dependencies: list[str] = field(default_factory=list)
    commodities: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    risks: list[dict] = field(default_factory=list)
    opportunities: list[dict] = field(default_factory=list)

    @property
    def is_useful(self) -> bool:
        """Whether this is worth showing anybody.

        A brief with no summary and no lists is the model having nothing to
        work with, which happens when somebody skipped every optional box.
        Showing it would be the product filling a page for the sake of it.
        """
        return bool(self.summary) and bool(
            self.dependencies or self.commodities or self.keywords
        )


def describe(user: User) -> str:
    """What the model is told. Only what the user themselves provided.

    Deliberately excludes revenue, cost mix and borrowings. None of them bear
    on what a business depends on -- a haulier burns diesel whether they turn
    over five million or fifty -- and a request that does not carry a figure
    cannot leak one.
    """
    profile = user.profile
    if profile is None:
        return "No business profile has been filled in."

    industry = industry_by_slug(profile.industry)
    lines = [f"Industry: {industry.label}"]

    if profile.business_type:
        lines.append(f"Type: {profile.business_type.value.replace('_', ' ')}")
    if profile.primary_city:
        lines.append(f"Based in: {profile.primary_city}")
    if profile.description:
        lines.append(f"In their words: {profile.description[:800]}")
    if profile.main_products:
        lines.append(f"What they sell: {profile.main_products[:400]}")
    if profile.main_materials:
        lines.append(f"What they buy: {profile.main_materials[:400]}")

    for key, value in (profile.operations or {}).items():
        label = key.replace("ops_", "").replace("_", " ")
        lines.append(f"{label.capitalize()}: {str(value)[:200]}")

    return "\n".join(lines)


def _strings(raw, limit: int = MAX_ITEMS) -> list[str]:
    """A JSON list into clean short strings, dropping anything unusable."""
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        text = str(item or "").strip().strip(".,;").lower()
        if len(text) < 2 or len(text) > 80 or text in seen:
            continue
        # The model filling a list rather than answering.
        if text in {"n/a", "none", "other", "various", "business", "economy"}:
            continue
        seen.add(text)
        out.append(text)
    return out[:limit]


def _narratives(raw) -> list[dict]:
    """Risk and opportunity entries, each needing both halves to be useful."""
    if not isinstance(raw, list):
        return []
    out: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        why = str(item.get("why") or "").strip()
        # A title with no reason is a headline, and a reason with no title is
        # a paragraph. Neither is what this is for.
        if len(title) < 4 or len(why) < 12:
            continue
        out.append({"title": title[:140], "why": why[:400]})
    return out[:MAX_NARRATIVE]


def parse(payload: dict | None) -> Brief:
    """Validate a reply into a Brief. Never raises."""
    if not isinstance(payload, dict):
        return Brief()
    return Brief(
        summary=str(payload.get("summary") or "").strip()[:1200],
        sub_industry=str(payload.get("sub_industry") or "").strip()[:120],
        business_model=str(payload.get("business_model") or "").strip()[:200],
        dependencies=_strings(payload.get("dependencies")),
        commodities=_strings(payload.get("commodities")),
        keywords=_strings(payload.get("keywords")),
        risks=_narratives(payload.get("risks")),
        opportunities=_narratives(payload.get("opportunities")),
    )


def generate(db: Session, user: User, client: GroqClient | None = None) -> Brief:
    """Ask for a reading of this business. Stores nothing.

    Routed through `app.analysis.llm`, which sends this to Gemini where one is
    configured: reading a paragraph somebody wrote about their own company and
    working out what it exposes them to is the kind of judgement that repays a
    more capable model, and it happens once rather than per article.

    `client` is still honoured, because the tests pass a stub and the caller
    that wants a specific provider should get it.
    """
    from app.analysis import llm

    prompt = f"The business:\n\n{describe(user)}"

    if client is not None:
        result = client.complete(
            system=system_prompt(TASK),
            user=prompt,
            purpose=LlmPurpose.ANALYSIS,
            max_tokens=MAX_TOKENS,
        )
        db.add_all(result.log_rows())
        if not result.ok:
            log.warning(
                "business brief failed",
                extra={"user_id": user.id, "detail": (result.error or "")[:200]},
            )
            return Brief()
        return parse(result.data)

    # Cached on the prompt, which is built from the profile. Nothing about
    # this business changed means nothing to ask about, and a reader who
    # reloads the page should not be buying a second opinion -- it would also
    # be a slightly different one, which reads as the product changing its
    # mind. `describe(user)` changing is what expires it.
    def ask():
        answer = llm.complete(
            "business_profile",
            country=llm.country_of(user),
            system=system_prompt(TASK),
            user=prompt,
            purpose=LlmPurpose.ANALYSIS,
            max_tokens=MAX_TOKENS,
        )
        db.add_all(answer.log_rows())
        if not answer.ok:
            log.warning(
                "business brief failed",
                extra={"user_id": user.id, "detail": (answer.error or "")[:200]},
            )
        return answer

    data = llm.cached(
        db, user.id, "business_profile",
        llm.prompt_key("business_profile", prompt),
        ask,
    )
    return parse(data) if data else Brief()


def existing(db: Session, user: User) -> BusinessBrief | None:
    return db.scalars(
        select(BusinessBrief).where(BusinessBrief.user_id == user.id)
    ).first()


def store(db: Session, user: User, brief: Brief, model: str = "") -> BusinessBrief | None:
    """Write a brief as a draft awaiting review.

    `reviewed_at` stays null. Nothing in the system acts on this row until a
    person has looked at it and said which parts they want.
    """
    if not brief.is_useful:
        return None

    row = existing(db, user) or BusinessBrief(user_id=user.id)
    row.summary = brief.summary or None
    row.sub_industry = brief.sub_industry or None
    row.business_model = brief.business_model or None
    row.dependencies = brief.dependencies or None
    row.commodities = brief.commodities or None
    row.keywords = brief.keywords or None
    row.risks = brief.risks or None
    row.opportunities = brief.opportunities or None
    row.model = model or None
    row.charter_version = CHARTER_VERSION
    row.generated_at = dt.datetime.now(dt.UTC)
    row.reviewed_at = None

    if row.id is None:
        db.add(row)
    db.commit()
    log.info("business brief stored", extra={"user_id": user.id})
    return row


def accept(db: Session, user: User, row: BusinessBrief, keywords: list[str],
           commodities: list[str]) -> None:
    """Take the parts of a brief the user agreed with into their own profile.

    This is the only path by which anything the model said about a business
    reaches what that business is sent. It runs when somebody presses a
    button, with exactly the items they ticked.
    """
    profile = user.profile
    if profile is not None:
        if keywords:
            have = {
                term.strip().lower()
                for term in (profile.monitoring_keywords or "").split(",")
                if term.strip()
            }
            merged = [*(term for term in (profile.monitoring_keywords or "").split(",")
                        if term.strip())]
            merged += [term for term in keywords if term.lower() not in have]
            profile.monitoring_keywords = ", ".join(term.strip() for term in merged)[:1000]

        if commodities:
            have = {
                term.strip().lower()
                for term in (profile.main_materials or "").split(",")
                if term.strip()
            }
            merged = [*(term for term in (profile.main_materials or "").split(",")
                        if term.strip())]
            merged += [term for term in commodities if term.lower() not in have]
            profile.main_materials = ", ".join(term.strip() for term in merged)[:2000]

    row.reviewed_at = dt.datetime.now(dt.UTC)
    row.accepted = {"keywords": keywords, "commodities": commodities}
    db.commit()
    log.info(
        "business brief reviewed",
        extra={"user_id": user.id, "keywords": len(keywords), "commodities": len(commodities)},
    )


def refresh(db: Session, user: User) -> BusinessBrief | None:
    """Generate and store in one step. A missing key is not an error.

    Passes no client, so `generate` routes and caches. It used to build a
    `GroqClient` here and hand it down, which pinned the brief to Groq and
    took the uncached branch -- in the one caller that most wants both,
    since it runs unattended and a brief whose profile has not changed
    should not be bought twice.
    """
    try:
        brief = generate(db, user)
    except GroqNotConfigured:
        log.info("business brief skipped: no API key")
        return None
    return store(db, user, brief, model=_answering_model(user))


def _answering_model(user) -> str:
    """Which model the brief task is routed to right now.

    Read back from the router rather than from a client this function built,
    so the name stored beside a brief cannot drift from the one that
    actually produced it when the routing table changes.
    """
    from app.analysis import llm

    return llm.client_for("business_profile", llm.country_of(user)).model

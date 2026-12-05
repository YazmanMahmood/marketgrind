"""Proposing companies a business might want to watch.

This is the one service in the system that asks the model for names it has not
been given, and that makes it the one with the sharpest tension in the brief:
*"Groq should suggest potential competitors"* sits beside *"Do not invent
competitors."*

The resolution is structural, not a matter of prompt wording.

**A suggestion is a question, not a claim.** Every name returned here is
stored with `status = SUGGESTED`. In that state it is not counted in a
watchlist, never matched against an article, never appears in a competitor
comparison, and never produces a development. It exists in exactly one place:
a list headed "are these your competitors?", each with the model's reason
beside it, each with Confirm and Dismiss. Nothing happens until a person
answers.

**Nothing is asserted about them.** The model is asked for a name, a sector
and a one-line reason for proposing it. It is not asked for revenue, market
share, headcount, pricing or recent activity, because it has no evidence for
any of those and a field invites an answer. Everything this product later
shows about a confirmed company comes from an article with a sentence
attached.

**A rejection is remembered.** A dismissed name is kept with
`status = REJECTED` so it is never proposed again. Asking twice is how a
feature teaches people to ignore it.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.charter import system_prompt
from app.analysis.groq_client import GroqClient, GroqNotConfigured
from app.business.industries import industry_by_slug
from app.logging import get_logger
from app.models.enums import CompanyRelationship, LlmPurpose, WatchStatus
from app.models.user import TrackedCompany, User
from app.sources.normalize import normalize_company

log = get_logger("competitors")

#: How many names to ask for. Enough to be useful, few enough that a person
#: will actually read them all before deciding.
WANTED = 6

#: A suggestion carries no evidence, so the token budget is small. A reasoning
#: model still needs room to think before it answers -- see the health check.
MAX_TOKENS = 1200

TASK = """Your task: propose companies operating in Pakistan that the business \
described below may want to watch.

Rules for this task specifically:
- Propose only companies you are confident actually exist and operate in \
Pakistan. A plausible-sounding name is worse than a short list.
- Say nothing about their size, revenue, market share, pricing, customers or \
recent activity. You have no evidence for any of it and must not guess.
- "reason" is one short sentence on why this business might watch them, \
resting only on sector and location. Not a claim about what they have done.
- Prefer companies in the same sector and the same cities as the business.
- If you cannot think of real companies for this sector, return an empty list. \
An empty list is a correct answer.

Return JSON exactly:
{"suggestions": [{"name": "...", "sector": "...", "relationship": \
"competitor|customer|supplier", "reason": "..."}]}"""


@dataclass
class Suggestion:
    """One proposed name, before anybody has agreed to it."""

    name: str
    sector: str = ""
    relationship: CompanyRelationship = CompanyRelationship.COMPETITOR
    reason: str = ""


def _profile_brief(user: User) -> str:
    """What the model is told about the business. Deliberately small.

    Only the fields that bear on who a competitor might be. Revenue, cost mix
    and borrowings are none of this service's business and are not sent: the
    context assembly layer supplies what a task needs and nothing else, which
    is both a privacy position and a cheaper request.
    """
    profile = user.profile
    if profile is None:
        return "No business profile has been filled in."

    industry = industry_by_slug(profile.industry)
    lines = [
        f"Industry: {industry.label}",
        f"Based in: {profile.primary_city or 'not stated'}",
    ]
    if profile.business_type:
        lines.append(f"Type: {profile.business_type.value.replace('_', ' ')}")
    if profile.description:
        lines.append(f"What they do: {profile.description[:400]}")
    if profile.main_products:
        lines.append(f"What they sell: {profile.main_products[:300]}")
    if profile.main_materials:
        lines.append(f"What they buy: {profile.main_materials[:300]}")
    return "\n".join(lines)


def _known_names(db: Session, user: User) -> set[str]:
    """Everything already on this user's list, in any state.

    Including rejections. A name somebody has already dismissed must not come
    back round, and a name they already watch is not a suggestion.
    """
    return {
        row.normalized_name
        for row in db.scalars(
            select(TrackedCompany).where(TrackedCompany.user_id == user.id)
        )
    }


def parse(payload: dict | None) -> list[Suggestion]:
    """Validate the model's reply into suggestions, dropping anything odd.

    Separated from the call so it can be tested against a recorded reply, and
    so a malformed response produces an empty list rather than an exception on
    somebody's onboarding page.
    """
    if not isinstance(payload, dict):
        return []

    out: list[Suggestion] = []
    for raw in payload.get("suggestions") or []:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or "").strip()
        # A name that is one word of fewer than three letters, or that reads
        # like a placeholder, is the model filling a field rather than
        # answering.
        if len(name) < 3 or len(name) > 200:
            continue
        if name.lower() in {"n/a", "none", "unknown", "example", "company"}:
            continue

        try:
            relationship = CompanyRelationship(
                str(raw.get("relationship") or "competitor").strip().lower()
            )
        except ValueError:
            relationship = CompanyRelationship.COMPETITOR

        out.append(
            Suggestion(
                name=name,
                sector=str(raw.get("sector") or "").strip()[:120],
                relationship=relationship,
                reason=str(raw.get("reason") or "").strip()[:300],
            )
        )
    return out


def suggest(db: Session, user: User, client: GroqClient | None = None) -> list[Suggestion]:
    """Ask the model for names. Returns them; stores nothing."""
    client = client or GroqClient()
    result = client.complete(
        system=system_prompt(TASK),
        user=f"The business:\n\n{_profile_brief(user)}\n\nPropose up to {WANTED} companies.",
        purpose=LlmPurpose.ANALYSIS,
        max_tokens=MAX_TOKENS,
    )
    db.add(result.to_log())

    if not result.ok:
        log.warning(
            "competitor suggestions failed",
            extra={"user_id": user.id, "detail": (result.error or "")[:200]},
        )
        return []

    known = _known_names(db, user)
    fresh = [
        suggestion
        for suggestion in parse(result.data)
        if normalize_company(suggestion.name) not in known
    ]
    return fresh[:WANTED]


def store(db: Session, user: User, suggestions: list[Suggestion]) -> int:
    """Write suggestions to the watchlist in the SUGGESTED state.

    They are questions at this point. `is_watched` is false for every one of
    them, so nothing else in the system will treat them as companies this user
    watches until somebody confirms.
    """
    known = _known_names(db, user)
    added = 0
    for suggestion in suggestions:
        key = normalize_company(suggestion.name)
        if not key or key in known:
            continue
        known.add(key)
        db.add(
            TrackedCompany(
                user_id=user.id,
                name=suggestion.name[:200],
                normalized_name=key[:200],
                sector=suggestion.sector or None,
                relationship_type=suggestion.relationship,
                status=WatchStatus.SUGGESTED,
                suggestion_note=suggestion.reason or None,
                enabled=True,
            )
        )
        added += 1
    if added:
        db.commit()
    log.info("competitor suggestions stored", extra={"user_id": user.id, "count": added})
    return added


def decide(db: Session, company: TrackedCompany, confirmed: bool) -> None:
    """Record a person's answer to a suggestion."""
    company.status = WatchStatus.CONFIRMED if confirmed else WatchStatus.REJECTED
    company.decided_at = dt.datetime.now(dt.UTC)
    db.commit()


def pending(db: Session, user: User) -> list[TrackedCompany]:
    """Suggestions awaiting an answer, oldest first."""
    return list(
        db.scalars(
            select(TrackedCompany)
            .where(
                TrackedCompany.user_id == user.id,
                TrackedCompany.status == WatchStatus.SUGGESTED,
            )
            .order_by(TrackedCompany.id)
        )
    )


def refresh(db: Session, user: User) -> int:
    """Suggest and store in one step, for onboarding and the manual button.

    A missing API key is not an error here: competitor discovery is a help,
    not a dependency, and a deployment without a key should still let somebody
    finish signing up.
    """
    try:
        return store(db, user, suggest(db, user))
    except GroqNotConfigured:
        log.info("competitor discovery skipped: no API key")
        return 0

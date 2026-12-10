"""Putting one estimate together, and writing it down.

This is the only file in the package that touches the database. It gathers the
three inputs -- the facts the model read out of the article, the user's
profile, and the coefficients an admin may have retuned -- hands them to the
right formula, and stores the answer with everything behind it.

**Why the result is stored at all**, when the arithmetic is fast enough to
redo on every page view: because months from now somebody will ask where a
number came from, and the honest answer has to be reconstructible from the
profile they had *then* and the coefficients we were using *then*. Neither of
those is still available by the time the question gets asked. So the row keeps
the facts used, a snapshot of the profile, and the coefficient values, and
`impact_estimates` is an audit trail that happens to double as a cache.

**Why it is recomputed when the profile changes**: a cached estimate that
quietly contradicts the profile a user has just edited is worse than no cache.
The stored snapshot is compared with the current one, and any difference --
or a change to the formula version -- means the row is worked out again.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.countries import DEFAULT_CURRENCY
from app.impact import coefficients as dials
from app.impact.formulas import FORMULAS, FactView, Outcome
from app.impact.profile import exposure_of
from app.logging import get_logger
from app.models.content import Article, ExtractedFact
from app.models.enums import Topic
from app.models.impact import ImpactEstimate
from app.models.matching import Match
from app.models.user import BusinessProfile, User

log = get_logger("impact")

#: Bumped whenever the arithmetic changes. Old rows keep the version that made
#: them, so an estimate from last month stays explainable by the formulas that
#: actually produced it rather than by today's. Bumping it is also what makes
#: every stored estimate recompute on next sight, which is why the bump is the
#: second half of any change to a formula.
#:
#: 2 -- derives the base price when an article states the new level and the
#:      size of the step but not the level before it ("petrol up Rs2 to
#:      Rs313"). Version 1 refused those, which is most fuel revisions.
FORMULA_VERSION = "2"

#: How far back the batch pass looks for matches that have no estimate yet.
ESTIMATE_WINDOW = dt.timedelta(days=3)


def quantifiable(topic: Topic | None) -> bool:
    """Whether this topic gets a money figure at all.

    Two lists have to agree: the one in `enums.IMPACT_QUANTIFIABLE`, which the
    topic seed data and the interface read, and the formulas actually
    implemented here. `tests/test_impact.py` asserts they do.
    """
    return topic is not None and topic in FORMULAS


def profile_snapshot(profile: BusinessProfile | None) -> dict:
    """The profile fields that can change an answer, and nothing else.

    Only these are compared to decide whether a stored estimate is stale.
    Including, say, the company name would invalidate every estimate a user
    has whenever they fix a typo in it.
    """
    if profile is None:
        return {}

    def number(value):
        return None if value is None else float(value)

    return {
        "industry": profile.industry,
        "size": profile.size.value if profile.size else None,
        "revenue_range": profile.revenue_range.value if profile.revenue_range else None,
        # The unit every money figure below is counted in. In the snapshot
        # because it changes what an answer means: the same 6,200 is a
        # different claim in rupees and in riyals, so a business that
        # corrects its currency must get its estimates worked out again.
        "currency": profile.currency or DEFAULT_CURRENCY,
        "monthly_revenue": number(profile.monthly_revenue),
        "pct_raw_materials": number(profile.pct_raw_materials),
        "pct_fuel_transport": number(profile.pct_fuel_transport),
        "pct_energy": number(profile.pct_energy),
        "pct_labour": number(profile.pct_labour),
        "pct_other": number(profile.pct_other),
        "pct_imported_materials": number(profile.pct_imported_materials),
        "pct_usd_exposure": number(profile.pct_usd_exposure),
        "borrowings": number(profile.borrowings),
        "has_foreign_debt": bool(profile.has_foreign_debt),
        "main_materials": profile.main_materials,
    }


def facts_for(db: Session, article_id: int) -> list[FactView]:
    """Every figure read out of this article, flattened for the formulas."""
    rows = db.scalars(
        select(ExtractedFact)
        .where(ExtractedFact.article_id == article_id)
        .order_by(ExtractedFact.id)
    ).all()
    return [FactView.of(row) for row in rows]


def compute(db: Session, user: User, article: Article) -> Outcome:
    """Work out one estimate. Reads the database; writes nothing.

    Separated from the storing so that the admin portal, a test and a
    command-line preview can all ask "what would this say?" without leaving a
    row behind.
    """
    topic = article.effective_topic
    if not quantifiable(topic):
        return Outcome.cannot(
            "This one does not come with a figure we can put a price on. The "
            "summary above is the whole of what we know."
        )

    profile = user.profile
    industry = (profile.industry if profile else "") or ""
    loaded = dials.load(db, topic, industry)
    exposure = exposure_of(profile, loaded)

    facts = facts_for(db, article.id)
    if not facts:
        return Outcome.cannot(
            "We cannot estimate the cost of this one: the article gives no "
            "figure to work from."
        )

    outcome = FORMULAS[topic](facts, exposure, loaded)

    # The profile's own assumptions -- the revenue basis, a cost mix that does
    # not add to a hundred -- belong on every estimate that used them, and
    # only on the ones that got far enough to use them.
    if outcome.estimated:
        outcome.assumptions = [*exposure.assumptions, *outcome.assumptions]
    return outcome


def estimate_for(
    db: Session, user: User, article: Article, *, commit: bool = True
) -> ImpactEstimate:
    """The stored estimate for this user and this article, fresh.

    Returns the existing row when it is still valid, and recomputes in place
    when the profile or the formula version has moved on. Either way the
    caller gets a row it can render.
    """
    existing = db.scalars(
        select(ImpactEstimate).where(
            ImpactEstimate.user_id == user.id,
            ImpactEstimate.article_id == article.id,
        )
    ).first()

    snapshot = profile_snapshot(user.profile)
    if (
        existing is not None
        and existing.formula_version == FORMULA_VERSION
        and existing.profile_snapshot == snapshot
    ):
        return existing

    outcome = compute(db, user, article)
    row = existing or ImpactEstimate(user_id=user.id, article_id=article.id)
    _apply(row, outcome, article, snapshot, db)

    if existing is None:
        db.add(row)
    if commit:
        db.commit()
    return row


def as_row(
    outcome: Outcome, topic: Topic, row: ImpactEstimate | None = None
) -> ImpactEstimate:
    """An outcome copied onto a row. Touches no database.

    Separate from `_apply` so that the style guide can render a real estimate
    -- worked out by the real formulas -- on a laptop with no Postgres
    running. A style guide showing a hand-written sample of a component whose
    whole job is honesty would be an odd thing to ship.
    """
    row = row or ImpactEstimate()
    row.topic = topic
    row.estimated = outcome.estimated
    row.unestimable_reason = (
        outcome.unestimable_reason[:200] if outcome.unestimable_reason else None
    )

    row.impact_low_amount = outcome.money.low if outcome.money else None
    row.impact_high_amount = outcome.money.high if outcome.money else None
    # Stored as a fraction, not as 0-100: 0.0123 is 1.23% of monthly cost.
    row.impact_low_pct = outcome.pct_of_cost.low if outcome.pct_of_cost else None
    row.impact_high_pct = outcome.pct_of_cost.high if outcome.pct_of_cost else None

    row.confidence = outcome.confidence
    row.time_horizon = outcome.time_horizon
    row.effect_channel = outcome.effect_channel
    row.explanation = outcome.explanation or None
    row.assumptions = outcome.assumptions or None
    row.suggested_actions = outcome.actions or None

    row.formula_version = FORMULA_VERSION
    row.facts_used = outcome.facts_used or None
    return row


def _apply(
    row: ImpactEstimate,
    outcome: Outcome,
    article: Article,
    snapshot: dict,
    db: Session,
) -> None:
    """Copy an outcome onto a row, including everything behind it."""
    topic = article.effective_topic or Topic.OTHER
    as_row(outcome, topic, row)
    row.profile_snapshot = snapshot
    # Taken from the snapshot rather than the live profile, so the figure and
    # the currency it is counted in can never disagree: both come from the
    # same reading of the profile.
    row.currency = snapshot.get("currency") or DEFAULT_CURRENCY
    # Every dial in force for this topic, read back from the loader rather
    # than passed along by the formula. Recording the whole set rather than
    # only the ones asked for costs one more query and means a formula cannot
    # forget to record a dial -- and that a later reader can see what the rest
    # of the table said at the time, not just the parts that were multiplied.
    row.coefficients_used = _coefficients_used(db, topic, snapshot.get("industry") or "")


def _coefficients_used(db: Session, topic: Topic, industry: str) -> dict:
    loaded = dials.load(db, topic, industry)
    for key in ("cost_to_revenue", *(item.key for item in dials.DEFAULTS if item.topic == topic)):
        loaded.get(key, topic)
    return loaded.used


def run_estimates(db: Session, limit: int = 200) -> int:
    """Work out the estimates for recent matches that need one.

    Runs on the worker so that an estimate is already there when a user opens
    the alert, rather than being computed while they wait. Nothing here is
    required for correctness -- `estimate_for` would do the same work on the
    page -- so a failure is a slower page, not a wrong one.
    """
    cutoff = dt.datetime.now(dt.UTC) - ESTIMATE_WINDOW

    rows = db.execute(
        select(Match, Article)
        .join(Article, Match.article_id == Article.id)
        .outerjoin(
            ImpactEstimate,
            (ImpactEstimate.user_id == Match.user_id)
            & (ImpactEstimate.article_id == Match.article_id),
        )
        .where(
            Match.matched_at >= cutoff,
            # Only topics that have a formula, decided here and not after the
            # fetch. A match on any other topic never gets a row, so it
            # answered this query every time; once there were more than
            # `limit` recent ones they filled every slot, and the fuel
            # revisions behind them were never reached. The admin's
            # correction is honoured the way `effective_topic` does it.
            func.coalesce(Article.override_topic, Article.topic).in_(list(FORMULAS)),
            # No estimate yet, or one made by arithmetic we have since
            # changed. Without the second condition a formula fix reaches a
            # user only when they happen to open that alert -- the page
            # recomputes on sight -- while the dashboard goes on showing the
            # figure, or the refusal, that the old version produced.
            (ImpactEstimate.id.is_(None))
            | (ImpactEstimate.formula_version != FORMULA_VERSION),
        )
        .order_by(desc(Match.matched_at))
        .limit(limit)
    ).all()

    done = 0
    for match, article in rows:
        # The query already said so; this is the same rule read from the
        # object, so the two cannot drift without a test noticing.
        if not quantifiable(article.effective_topic):
            continue
        user = db.get(User, match.user_id)
        if user is None:
            continue
        estimate_for(db, user, article, commit=False)
        done += 1

    if done:
        db.commit()
    log.info("estimates written", extra={"count": done, "candidates": len(rows)})
    return done


#: How far back a profile change reaches. The impact page offers windows up
#: to a year, so an estimate older than this is one nobody will be shown.
REFRESH_REACH = dt.timedelta(days=365)


def refresh_for_user(db: Session, user: User, limit: int = 500) -> int:
    """Bring every estimate this user can see into line with their profile.

    `run_estimates` only looks for matches with no estimate or one made by
    an older formula, which is right for the scheduled pass and wrong at the
    one moment the profile moves: a reader who fills in their costs had
    every "we cannot price this" written against the empty profile, and
    nothing on the worker would ever revisit them. The impact page then
    went on saying "nothing priced yet" after the thing that would price it
    had been answered. Called from the settings saves, so the page is right
    the next time it is opened. Pure arithmetic; no model call.

    Returns how many estimates were recomputed.
    """
    cutoff = dt.datetime.now(dt.UTC) - REFRESH_REACH
    rows = db.execute(
        select(Article)
        .join(Match, Match.article_id == Article.id)
        .where(
            Match.user_id == user.id,
            Match.matched_at >= cutoff,
            func.coalesce(Article.override_topic, Article.topic).in_(list(FORMULAS)),
        )
        .order_by(desc(Match.matched_at))
        .limit(limit)
    ).all()

    snapshot = profile_snapshot(user.profile)
    done = 0
    for (article,) in rows:
        if not quantifiable(article.effective_topic):
            continue
        existing = db.scalars(
            select(ImpactEstimate).where(
                ImpactEstimate.user_id == user.id,
                ImpactEstimate.article_id == article.id,
            )
        ).first()
        if (
            existing is not None
            and existing.formula_version == FORMULA_VERSION
            and existing.profile_snapshot == snapshot
        ):
            continue
        estimate_for(db, user, article, commit=False)
        done += 1

    if done:
        db.commit()
    log.info("estimates refreshed for profile change", extra={"user_id": user.id, "count": done})
    return done


def recent_for(db: Session, user_id: int, since: dt.datetime, limit: int = 3) -> list:
    """This user's most recent estimates that actually have a figure.

    Used by the dashboard. Deliberately returns the individual estimates
    rather than a total: two outlets reporting the same OGRA revision are two
    articles, and adding their estimates together would count one fuel rise
    twice.
    """
    return list(
        db.execute(
            select(ImpactEstimate, Article)
            .join(Article, ImpactEstimate.article_id == Article.id)
            .join(
                Match,
                (Match.article_id == ImpactEstimate.article_id)
                & (Match.user_id == ImpactEstimate.user_id),
            )
            .where(
                ImpactEstimate.user_id == user_id,
                ImpactEstimate.estimated.is_(True),
                ImpactEstimate.impact_low_amount.is_not(None),
                Match.matched_at >= since,
            )
            .order_by(desc(Match.matched_at))
            .limit(limit)
        ).all()
    )


#: The topics that have a formula. Named here so that a reader of
#: `enums.IMPACT_QUANTIFIABLE` can find the code that has to agree with it --
#: one list drives the seed data and the interface, the other decides what
#: actually gets computed, and `tests/test_impact.py` fails if they drift.
QUANTIFIABLE_TOPICS = frozenset(FORMULAS)

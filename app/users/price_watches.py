"""Price watch: a threshold on a tracked price, and the alert when it is crossed.

The figure that trips a watch is a verified one: a row in `extracted_facts`,
which holds only numbers found in the article's own text (app/analysis/
verify.py) and from a source in the reader's own markets. It must be printed
after the watch was set -- a watch set on a price already past its threshold
would otherwise fire at once on old news -- and in the unit the reader saw.
Nothing is interpolated: a price that jumps from below to well above fires
on the figure that jumped, not on a value in between.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.logging import get_logger
from app.models.content import Article, ExtractedFact
from app.models.source import Source
from app.models.user import User
from app.models.workspace import PriceWatch

log = get_logger("alerts")

DIRECTIONS = ("above", "below")
#: A reader's watches are few; this caps a form being driven by a script.
MAX_PER_USER = 50


def crosses(direction: str, threshold: float, value: float) -> bool:
    return value > threshold if direction == "above" else value < threshold


def create(db: Session, user: User, commodity: str, direction: str, threshold: float,
           unit: str | None) -> PriceWatch:
    if direction not in DIRECTIONS:
        raise ValueError("Choose above or below.")
    if not commodity.strip():
        raise ValueError("Choose a price to watch.")
    count = db.scalar(select(func.count(PriceWatch.id)).where(PriceWatch.user_id == user.id)) or 0
    if count >= MAX_PER_USER:
        raise ValueError(f"You can keep up to {MAX_PER_USER} price watches.")
    watch = PriceWatch(
        user_id=user.id, commodity=commodity.strip()[:80], direction=direction,
        threshold=threshold, unit=(unit or None), active=True,
        created_at=dt.datetime.now(dt.UTC),
    )
    db.add(watch)
    db.commit()
    return watch


def for_user(db: Session, user: User) -> list[PriceWatch]:
    return list(db.scalars(
        select(PriceWatch)
        .where(PriceWatch.user_id == user.id)
        .order_by(PriceWatch.created_at.desc())
    ))


def rearm(db: Session, watch: PriceWatch) -> None:
    """Start watching again from now, after it fired."""
    watch.active = True
    watch.triggered_at = None
    watch.triggered_value = None
    watch.triggered_fact_id = None
    watch.created_at = dt.datetime.now(dt.UTC)
    db.commit()


@dataclass
class Fired:
    watch: PriceWatch
    fact: ExtractedFact
    article: Article


def first_crossing(
    db: Session, watch: PriceWatch, markets: tuple[str, ...] | None
) -> tuple[ExtractedFact, Article] | None:
    """The earliest verified figure since the watch was set that crosses it."""
    query = (
        select(ExtractedFact, Article)
        .join(Article, Article.id == ExtractedFact.article_id)
        .where(
            ExtractedFact.commodity == watch.commodity,
            ExtractedFact.new_value.is_not(None),
            Article.fetched_at >= watch.created_at,
        )
        .order_by(Article.published_at.asc().nullslast(), ExtractedFact.id.asc())
    )
    if markets:
        query = query.join(Source, Source.id == Article.source_id).where(
            Source.country.in_(list(markets))
        )
    for fact, article in db.execute(query).all():
        if watch.unit and (fact.unit or "").lower() != watch.unit.lower():
            continue
        if crosses(watch.direction, float(watch.threshold), float(fact.new_value)):
            return fact, article
    return None


def alert_text(watch: PriceWatch, fact: ExtractedFact, article: Article) -> tuple[str, list[str]]:
    """The subject and lines of the alert, every figure from the fact."""
    name = watch.commodity.replace("_", " ")
    unit = (fact.unit or "").replace("_", " ")
    source = article.source.name if getattr(article, "source", None) else "A source"
    subject = f"{name.capitalize()} is {watch.direction} your {float(watch.threshold):g}"
    lines = [
        f"{source} printed {name} at {float(fact.new_value):g} {unit}".rstrip()
        + f", {watch.direction} the {float(watch.threshold):g} you set.",
        f'From the article: "{(fact.evidence or article.display_title)[:300]}"',
        "This watch has now fired. Set it again on the prices page to keep watching.",
    ]
    return subject, lines


def check_all(db: Session, send=None) -> list[Fired]:
    """Fire every active watch whose threshold a new verified figure crossed."""
    from app.alerts.outbound import send_alert
    from app.alerts.render import base_url
    from app.business.dependencies import markets_of

    send = send or send_alert
    fired: list[Fired] = []
    watches = db.scalars(select(PriceWatch).where(PriceWatch.active.is_(True))).all()
    for watch in watches:
        user = db.get(User, watch.user_id)
        if user is None:
            continue
        hit = first_crossing(db, watch, markets_of(user))
        if hit is None:
            continue
        fact, article = hit
        watch.active = False
        watch.triggered_at = dt.datetime.now(dt.UTC)
        watch.triggered_value = float(fact.new_value)
        watch.triggered_fact_id = fact.id
        db.commit()
        subject, lines = alert_text(watch, fact, article)
        send(db, user, subject, lines, f"{base_url().rstrip('/')}/feed/{article.id}")
        fired.append(Fired(watch, fact, article))
        log.info("price watch fired", extra={"user_id": user.id, "watch_id": watch.id})
    return fired

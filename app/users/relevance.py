"""Relevance feedback and mutes: what a reader says they do not want.

Two things a reader can do from any feed item, and what each changes:

  Useful / Not relevant   a verdict stored on the match. Counted per
                          matching rule (company, what you buy, city, ...)
                          as a weight: (useful + 1) / (useful + not + 2).
                          Once a rule has at least MIN_VOTES verdicts and
                          its weight falls below TURN_DOWN_BELOW, the
                          matcher stops using that rule for this reader.
                          A plain rule, shown in Settings with its counts
                          and a reset; no model is trained on any of it.

  Mute                    a topic, a source or a company. New items with
                          it are not matched, and items already in the
                          feed are hidden. Settings lists every mute with
                          an undo.

Nothing is deleted: undo and reset write a timestamp.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from sqlalchemy import and_, func, not_, or_, select
from sqlalchemy.orm import Session

from app.models.enums import MatchReason, Topic

VERDICTS = ("useful", "not_relevant")
KINDS = ("topic", "source", "company")
MIN_VOTES = 5
TURN_DOWN_BELOW = 0.25
MAX_MUTES = 100

RULE_LABELS = {
    MatchReason.COMPANY: "A company you track",
    MatchReason.DEPENDENCY: "Something you buy",
    MatchReason.CITY: "A city you are in",
    MatchReason.INDUSTRY: "Your own sector",
    MatchReason.KEYWORD: "A term you watch",
    MatchReason.TOPIC: "A topic you follow",
}


@dataclass
class Mutes:
    topics: set[str] = field(default_factory=set)
    sources: set[int] = field(default_factory=set)
    #: normalised company name -> label
    companies: dict[str, str] = field(default_factory=dict)

    def __bool__(self) -> bool:
        return bool(self.topics or self.sources or self.companies)


@dataclass
class RuleWeight:
    reason: MatchReason
    useful: int
    not_relevant: int

    @property
    def weight(self) -> float:
        return (self.useful + 1) / (self.useful + self.not_relevant + 2)

    @property
    def turned_down(self) -> bool:
        return self.useful + self.not_relevant >= MIN_VOTES and self.weight < TURN_DOWN_BELOW

    @property
    def label(self) -> str:
        return RULE_LABELS.get(self.reason, self.reason.value)


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def set_feedback(db: Session, match, verdict: str | None) -> str | None:
    """Record or clear a verdict on one item."""
    if verdict is not None and verdict not in VERDICTS:
        raise ValueError("Unknown verdict.")
    match.feedback = verdict
    match.feedback_at = _now() if verdict else None
    db.commit()
    return verdict


def active_mutes(db: Session, user_id: int) -> list:
    from app.models.workspace import Mute

    return list(
        db.scalars(
            select(Mute)
            .where(Mute.user_id == user_id, Mute.undone_at.is_(None), Mute.kind != "reset")
            .order_by(Mute.created_at.desc())
        )
    )


def mutes_for(db: Session, user_id: int) -> Mutes:
    out = Mutes()
    for row in active_mutes(db, user_id):
        if row.kind == "topic":
            out.topics.add(row.value)
        elif row.kind == "source" and row.value.isdigit():
            out.sources.add(int(row.value))
        elif row.kind == "company":
            out.companies[row.value] = row.label
    return out


def mute(db: Session, user, kind: str, value: str, label: str):
    """Mute one topic, source or company. Muting it twice is one mute."""
    from app.models.workspace import Mute
    from app.sources.normalize import normalize_company

    if kind not in KINDS:
        raise ValueError("Unknown kind.")
    value = (value or "").strip()
    if kind == "topic":
        # Stored by enum name, as the topic columns store it.
        value = Topic(value).name  # raises ValueError for a topic that does not exist
    elif kind == "source" and not value.isdigit():
        raise ValueError("Unknown source.")
    elif kind == "company":
        value = normalize_company(value)
    if not value:
        raise ValueError("Nothing to mute.")
    existing = db.scalar(
        select(Mute).where(Mute.user_id == user.id, Mute.kind == kind, Mute.value == value, Mute.undone_at.is_(None))
    )
    if existing is not None:
        return existing
    if len(active_mutes(db, user.id)) >= MAX_MUTES:
        raise ValueError(f"You can keep up to {MAX_MUTES} mutes.")
    row = Mute(user_id=user.id, kind=kind, value=value[:200], label=(label or value).strip()[:200])
    db.add(row)
    db.commit()
    return row


def undo(db: Session, user, mute_id: int) -> bool:
    from app.models.workspace import Mute

    row = db.get(Mute, mute_id)
    if row is None or row.user_id != user.id or row.undone_at is not None:
        return False
    row.undone_at = _now()
    db.commit()
    return True


def _resets(db: Session, user_id: int) -> dict[str, dt.datetime]:
    from app.models.workspace import Mute

    rows = db.execute(
        select(Mute.value, func.max(Mute.created_at))
        .where(Mute.user_id == user_id, Mute.kind == "reset")
        .group_by(Mute.value)
    ).all()
    return {value: at for value, at in rows}


def rule_weights(db: Session, user_id: int) -> list[RuleWeight]:
    """Each rule's verdicts since it was last reset."""
    from app.models.matching import Match

    resets = _resets(db, user_id)
    counts: dict[MatchReason, list[int]] = {}
    rows = db.execute(
        select(Match.reason, Match.feedback, Match.feedback_at)
        .where(Match.user_id == user_id, Match.feedback.is_not(None))
    ).all()
    for reason, verdict, at in rows:
        since = resets.get(reason.value)
        if since is not None and at is not None and at <= since:
            continue
        pair = counts.setdefault(reason, [0, 0])
        pair[0 if verdict == "useful" else 1] += 1
    return [
        RuleWeight(reason=reason, useful=pair[0], not_relevant=pair[1])
        for reason, pair in sorted(counts.items(), key=lambda kv: kv[0].value)
    ]


def turned_down(db: Session, user_id: int) -> set[MatchReason]:
    return {row.reason for row in rule_weights(db, user_id) if row.turned_down}


def reset_rule(db: Session, user, reason: str) -> None:
    """Start a rule's count again, so it is used again."""
    from app.models.workspace import Mute

    chosen = MatchReason(reason)
    db.add(Mute(user_id=user.id, kind="reset", value=chosen.value, label=RULE_LABELS.get(chosen, chosen.value)))
    db.commit()


def is_muted(mutes: Mutes | None, article, article_companies: set[str]) -> bool:
    if not mutes:
        return False
    topic = article.effective_topic
    if topic is not None and topic.name in mutes.topics:
        return True
    if article.source_id in mutes.sources:
        return True
    return bool(article_companies & set(mutes.companies))


def feed_conditions(user_id: int) -> list:
    """SQL conditions that hide muted items already in the feed.

    Subqueries against `mutes` rather than a list loaded first, so the feed
    stays at its two queries (the count and the page). Topics are compared
    by the stored enum name, which is what the topic columns hold.
    """
    from sqlalchemy import String, cast

    from app.models.content import Article, ArticleCompany
    from app.models.matching import Match
    from app.models.workspace import Mute

    def live(kind: str):
        return select(Mute.id).where(Mute.user_id == user_id, Mute.kind == kind, Mute.undone_at.is_(None))

    topic = cast(func.coalesce(Article.override_topic, Article.topic), String)
    muted_topic = live("topic").where(Mute.value == topic).exists()
    muted_source = live("source").where(Mute.value == cast(Article.source_id, String)).exists()
    muted_company = (
        live("company")
        .where(
            or_(
                and_(Match.reason == MatchReason.COMPANY, func.lower(Match.matched_value) == func.lower(Mute.label)),
                select(ArticleCompany.id)
                .where(ArticleCompany.article_id == Article.id, func.lower(ArticleCompany.name) == func.lower(Mute.label))
                .exists(),
            )
        )
        .exists()
    )
    return [not_(muted_topic), not_(muted_source), not_(muted_company)]

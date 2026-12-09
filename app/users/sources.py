"""Where a reader's intelligence comes from, as they would ask it.

The admin source monitor answers an operator's questions: HTTP status,
response time, consecutive failures, robots. A reader has two different
ones -- "which publications is this product reading for me?" and "why has
nothing arrived from Dawn lately?" -- and this module answers those from
the same rows without exposing the plumbing.

Each source is reduced to one of six states in the reader's words:

  reading       collected, and it produced something new recently
  quiet         collected and reachable, but nothing new for a while --
                the failure mode that looks healthy, which is why it is
                told apart from the next two
  failing       collected, but the last attempts failed
  unreachable   it refuses us (robots or a 403), or has no usable feed
  not yet read  collected, never fetched successfully
  off           not collected right now

And two counts over the window: what the source published, and how much of
that reached *this* reader. The gap between them is the point: a source
that publishes two hundred pieces of which three matched is doing its job,
and a reader who sees both numbers can tell that from a source that has
gone silent.

Credibility is deliberately not published. It is a number we assigned,
not something measured, and on a page beside real counts it would read
as one.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.admin.stats import SILENT_SOURCE_DAYS
from app.models.content import Article
from app.models.enums import SourceStatus
from app.models.matching import Match
from app.models.source import Source
from app.models.user import User

WINDOW_CHOICES = (30, 90, 180, 365)
DEFAULT_WINDOW = 90

STATES = ("reading", "quiet", "failing", "unreachable", "not_yet_read", "off")


@dataclass
class Entry:
    id: int
    name: str
    domain: str
    tier: str
    category: str
    language: str
    method: str
    state: str
    #: When it last produced an article we had not seen; the reader's
    #: "is this alive?" question.
    last_new_item_at: dt.datetime | None
    #: Articles this source published in the window, everyone's.
    published: int = 0
    #: Of those, how many matched this reader.
    reached: int = 0
    #: The reader's latest match from it.
    latest_article_id: int | None = None
    latest_title: str | None = None
    latest_published_at: dt.datetime | None = None


@dataclass
class Summary:
    total: int = 0
    collecting: int = 0
    quiet: int = 0
    reached_from: int = 0


@dataclass
class Sources:
    items: list[Entry]
    summary: Summary
    window_days: int
    silent_after_days: int = SILENT_SOURCE_DAYS


def window_for(days: int | None) -> int:
    return days if days in WINDOW_CHOICES else DEFAULT_WINDOW


def state_of(source: Source, now: dt.datetime | None = None) -> str:
    """One word for how a source is doing, from the collector's columns.

    The order matters. "off" first, because a switched-off source's health
    columns describe its past, not its present. Then the states a reader
    cannot fix are named before the one that merely needs patience.
    """
    if not source.collecting:
        return "off"
    if source.status in (SourceStatus.BLOCKED, SourceStatus.UNSUPPORTED):
        return "unreachable"
    if source.status == SourceStatus.FAILING:
        return "failing"
    if source.last_success_at is None:
        return "not_yet_read"
    cutoff = (now or dt.datetime.now(dt.UTC)) - dt.timedelta(days=SILENT_SOURCE_DAYS)
    if source.last_new_item_at is None or source.last_new_item_at < cutoff:
        return "quiet"
    return "reading"


def build(
    db: Session, user: User, days: int = DEFAULT_WINDOW, q: str | None = None
) -> Sources:
    """Every source, the ones that reached this reader first."""
    since = dt.datetime.now(dt.UTC) - dt.timedelta(days=days)

    sources = list(db.scalars(select(Source).order_by(Source.tier_rank, Source.name)))

    published = dict(
        db.execute(
            select(Article.source_id, func.count(Article.id))
            .where(Article.published_at >= since)
            .group_by(Article.source_id)
        ).all()
    )

    # This reader's matches per source, and the newest one from each: a
    # row number per source rather than one query per source.
    ranked = (
        select(
            Article.source_id.label("source_id"),
            Article.id.label("article_id"),
            func.row_number()
            .over(
                partition_by=Article.source_id,
                order_by=(Article.published_at.desc().nullslast(), Article.id.desc()),
            )
            .label("rank"),
        )
        .join(Match, Match.article_id == Article.id)
        .where(Match.user_id == user.id, Article.published_at >= since)
        .subquery()
    )
    reached = dict(
        db.execute(
            select(ranked.c.source_id, func.count(ranked.c.article_id)).group_by(
                ranked.c.source_id
            )
        ).all()
    )
    latest: dict[int, Article] = {}
    for source_id, article in db.execute(
        select(ranked.c.source_id, Article)
        .join(Article, Article.id == ranked.c.article_id)
        .where(ranked.c.rank == 1)
    ).all():
        latest[source_id] = article

    needle = (q or "").strip().lower()
    items: list[Entry] = []
    for source in sources:
        if needle and needle not in source.name.lower() and needle not in source.domain.lower():
            continue
        newest = latest.get(source.id)
        items.append(
            Entry(
                id=source.id,
                name=source.name,
                domain=source.domain,
                tier=source.tier,
                category=source.category.value,
                language=source.language.value,
                method=source.method.value,
                state=state_of(source),
                last_new_item_at=source.last_new_item_at,
                published=int(published.get(source.id, 0)),
                reached=int(reached.get(source.id, 0)),
                latest_article_id=newest.id if newest else None,
                latest_title=newest.display_title if newest else None,
                latest_published_at=newest.published_at if newest else None,
            )
        )

    # What reached the reader comes first, then what is publishing at all.
    items.sort(key=lambda entry: (-entry.reached, -entry.published, entry.name.lower()))

    summary = Summary(
        total=len(sources),
        collecting=sum(1 for source in sources if source.collecting),
        quiet=sum(1 for source in sources if state_of(source) == "quiet"),
        reached_from=sum(1 for entry in items if entry.reached > 0),
    )
    return Sources(items=items, summary=summary, window_days=days)

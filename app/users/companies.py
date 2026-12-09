"""Every company the collected reporting has named, as a directory.

The competitors page is the reader's watchlist: companies they chose, with
what was reported about them. This is the other half -- every company the
analysis step pulled out of an article, whether or not anybody watches it
-- so a reader can see who is in the news in their market and start
watching one with a click.

A row here is a name grouped across articles by its normalised form, with
how often it was named, when it was first and last seen, and the latest
article. The name shown is the spelling the press used most. Nothing is
inferred about the company: no sector, no size, no relationship. Those are
for the reader to say, which is what `watch` asks.
"""

from __future__ import annotations

import datetime as dt
from collections import Counter
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.content import Article, ArticleCompany
from app.models.enums import CompanyRelationship, EvidenceLevel, WatchStatus
from app.models.user import TrackedCompany, User
from app.sources.normalize import normalize_company

WINDOW_CHOICES = (30, 90, 180, 365)
DEFAULT_WINDOW = 90


@dataclass
class Entry:
    """One company, across the articles that named it."""

    key: str
    name: str
    mentions: int = 0
    first_seen: dt.datetime | None = None
    last_seen: dt.datetime | None = None
    latest_article_id: int | None = None
    latest_title: str | None = None
    latest_source: str | None = None
    #: The reader's own watchlist row for this name, if they have one.
    tracked_id: int | None = None
    relationship: str | None = None
    spellings: Counter = field(default_factory=Counter)


def window_for(days: int | None) -> int:
    return days if days in WINDOW_CHOICES else DEFAULT_WINDOW


SCOPES = ("mine", "all")


def relevant_article_ids(db: Session, user: User, since: dt.datetime) -> set[int]:
    """Articles that concern this reader: the ones that matched them, and
    the ones the analysis labelled with their own sector.

    The directory used to list every company in every article we hold, so
    a weaving mill in Faisalabad opened it to Meezan Bank, four refineries
    and the Oil Companies Advisory Council -- the names from a PSX
    round-up and a petrol-pricing row, none of them anything to do with
    cloth. A company is relevant when the article that named it is.
    """
    from app.alerts.matching import load_interests
    from app.models.content import ArticleIndustry
    from app.models.matching import Match

    matched = set(
        db.scalars(
            select(Match.article_id).where(Match.user_id == user.id, Match.matched_at >= since)
        )
    )
    deps = load_interests(db, user).dependencies
    labels = sorted(deps.labels) if deps is not None else []
    sector = set(
        db.scalars(
            select(ArticleIndustry.article_id)
            .join(Article, Article.id == ArticleIndustry.article_id)
            .where(ArticleIndustry.industry.in_(labels), Article.published_at >= since)
        )
    ) if labels else set()
    return matched | sector


def directory(
    db: Session, user: User, days: int = DEFAULT_WINDOW, q: str | None = None,
    scope: str = "mine",
) -> list[Entry]:
    """Companies named in the window, most mentioned first.

    `scope` is "mine" -- named in reporting that concerns this reader --
    or "all", everyone the press named. The default is the reader's,
    because the other answer is not about them.
    """
    since = dt.datetime.now(dt.UTC) - dt.timedelta(days=days)
    conditions = [Article.published_at >= since]
    if scope != "all":
        wanted = relevant_article_ids(db, user, since)
        if not wanted:
            return []
        conditions.append(Article.id.in_(sorted(wanted)))
    rows = db.execute(
        select(ArticleCompany, Article)
        .join(Article, Article.id == ArticleCompany.article_id)
        .options(joinedload(Article.source))
        .where(*conditions)
        .order_by(Article.published_at.desc().nullslast())
    ).all()

    watched = {
        row.normalized_name: row
        for row in db.scalars(
            select(TrackedCompany).where(
                TrackedCompany.user_id == user.id,
                TrackedCompany.status == WatchStatus.CONFIRMED,
            )
        )
    }

    entries: dict[str, Entry] = {}
    for named, article in rows:
        key = named.normalized_name
        entry = entries.get(key)
        if entry is None:
            entry = entries[key] = Entry(key=key, name=named.name)
            tracked = watched.get(key)
            if tracked is not None:
                entry.tracked_id = tracked.id
                entry.relationship = tracked.relationship_type.value
        entry.mentions += 1
        entry.spellings[named.name] += 1
        when = article.published_at
        if when is not None:
            entry.first_seen = when if entry.first_seen is None else min(entry.first_seen, when)
            entry.last_seen = when if entry.last_seen is None else max(entry.last_seen, when)
        # Rows arrive newest first, so the first article seen is the latest.
        if entry.latest_article_id is None:
            entry.latest_article_id = article.id
            entry.latest_title = article.display_title
            entry.latest_source = article.source.name if article.source else None

    for entry in entries.values():
        entry.name = entry.spellings.most_common(1)[0][0]

    # The search runs after grouping, over every spelling, so a company's
    # counts and latest article do not change with the term typed. Applied
    # per row it did: "?q=limited" made "Lucky Cement" two mentions out of
    # five, because only the "Limited" spellings got through.
    needle = (q or "").strip().lower()
    found = [
        entry for entry in entries.values()
        if not needle or any(needle in spelling.lower() for spelling in entry.spellings)
    ]
    return sorted(found, key=lambda item: (-item.mentions, item.name.lower()))


def watch(
    db: Session, user: User, name: str, relationship: CompanyRelationship
) -> TrackedCompany:
    """Start watching a named company. Idempotent on the normalised name.

    The row is CONFIRMED -- the reader chose it, which is what confirmation
    means -- and OBSERVED, because it came from an article we hold, with
    the latest such article as its evidence. If the reader already watches
    the name, that row is returned and only its relationship is updated.
    """
    key = normalize_company(name)
    if not key:
        raise ValueError("That does not look like a company name.")

    existing = db.scalar(
        select(TrackedCompany).where(
            TrackedCompany.user_id == user.id, TrackedCompany.normalized_name == key
        )
    )
    if existing is not None:
        existing.relationship_type = relationship
        if existing.status is not WatchStatus.CONFIRMED:
            existing.status = WatchStatus.CONFIRMED
            existing.decided_at = dt.datetime.now(dt.UTC)
        db.commit()
        return existing

    latest = db.execute(
        select(ArticleCompany, Article)
        .join(Article, Article.id == ArticleCompany.article_id)
        .where(ArticleCompany.normalized_name == key)
        .order_by(Article.published_at.desc().nullslast())
        .limit(1)
    ).first()

    row = TrackedCompany(
        user_id=user.id,
        name=name.strip()[:200],
        normalized_name=key[:200],
        status=WatchStatus.CONFIRMED,
        relationship_type=relationship,
        decided_at=dt.datetime.now(dt.UTC),
        evidence_level=EvidenceLevel.OBSERVED if latest else EvidenceLevel.UNVERIFIED,
        evidence_article_id=latest[1].id if latest else None,
        evidence_url=latest[1].url if latest else None,
        evidence_snippet=latest[1].display_title if latest else None,
    )
    db.add(row)
    db.commit()
    return row

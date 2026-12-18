"""The queries behind the dashboard and the alert pages.

Separated from the routes for the same reason the admin portal's are: so each
one can be read and reasoned about on its own, and so that no page works
anything out in a template.

Everything here is scoped to one user. There is no query in this file that
can return another user's matches, because every one of them starts from
`Match.user_id` — which is the only real protection against the kind of bug
that shows somebody else's alerts.
"""

from __future__ import annotations

from app.sources.normalize import escape_like

import datetime as dt
from dataclasses import dataclass, field

from sqlalchemy import Select, and_, func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.config import get_settings
from app.models.content import Article, ArticleCompany, ExtractedFact
from app.models.enums import Topic, Urgency, WatchStatus
from app.models.matching import Match
from app.models.user import TrackedCompany, User

#: What "today" means on the dashboard. Not midnight-to-now: somebody opening
#: the page at 7 am wants last night's news, and an empty dashboard before
#: breakfast is a product that looks broken.
TODAY_WINDOW = dt.timedelta(hours=24)

PAGE_SIZE = 25


@dataclass
class FeedItem:
    """One article as a user sees it, with the reason it reached them."""

    match: Match
    article: Article

    @property
    def is_urgent(self) -> bool:
        return self.article.effective_urgency == Urgency.HIGH

    @property
    def unread(self) -> bool:
        return self.match.read_at is None


@dataclass
class Today:
    """Everything the dashboard shows, gathered in one place."""

    urgent: list[FeedItem] = field(default_factory=list)
    rest: list[FeedItem] = field(default_factory=list)
    unread_count: int = 0
    total_today: int = 0
    company_mentions: list[tuple[TrackedCompany, int]] = field(default_factory=list)
    latest_figures: list[ExtractedFact] = field(default_factory=list)
    #: (ImpactEstimate, Article) for today's alerts that carry a rupee figure.
    #: Individual rows, never a total -- see `estimates` below.
    estimates: list = field(default_factory=list)
    #: True when we could estimate but have not been given enough to try.
    can_estimate: bool = True

    @property
    def has_anything(self) -> bool:
        return bool(self.urgent or self.rest)


def _base(user_id: int) -> Select:
    """Every feed query starts here: this user's matches, with the article.

    `joinedload` on the source because every row renders the source name, and
    twenty-five extra queries to print twenty-five publisher names is the
    classic way a page gets slow without anyone noticing.
    """
    return (
        select(Match, Article)
        .join(Article, Match.article_id == Article.id)
        .options(joinedload(Article.source))
        .where(Match.user_id == user_id)
    )


def _items(rows) -> list[FeedItem]:
    return [FeedItem(match=match, article=article) for match, article in rows]


def today(db: Session, user: User) -> Today:
    """The dashboard."""
    since = dt.datetime.now(dt.UTC) - TODAY_WINDOW

    rows = db.execute(
        _base(user.id)
        .where(Match.matched_at >= since)
        .order_by(Article.published_at.desc().nullslast(), Match.matched_at.desc())
        .limit(60)
    ).all()

    items = _items(rows)
    result = Today(
        urgent=[item for item in items if item.is_urgent],
        rest=[item for item in items if not item.is_urgent],
        total_today=len(items),
        unread_count=sum(1 for item in items if item.unread),
    )

    result.company_mentions = company_mentions(db, user, since)
    result.latest_figures = recent_figures(db, user, since)
    result.estimates = estimates(db, user, since)
    result.can_estimate = bool(user.profile and user.profile.cost_mix_total)
    return result


def estimates(db: Session, user: User, since: dt.datetime, limit: int = 3) -> list:
    """Today's cost estimates, as individual rows rather than a total.

    Not summed, deliberately. Nine outlets covering one OGRA revision are nine
    articles, and adding their estimates together would charge the reader for
    the same fuel rise nine times. A total is the obvious thing to put on a
    dashboard and it would be wrong.
    """
    from app.impact.engine import recent_for

    return recent_for(db, user.id, since, limit=limit)


def company_mentions(
    db: Session, user: User, since: dt.datetime, limit: int = 6
) -> list[tuple[TrackedCompany, int]]:
    """How often each tracked company was named, in articles this user saw.

    Scoped through Match rather than counted across all articles: a user
    should not be told about mentions in articles they were never shown.
    """
    # Confirmed only: a suggested name is not one the reader watches.
    tracked = list(
        db.scalars(
            select(TrackedCompany).where(
                TrackedCompany.user_id == user.id,
                TrackedCompany.enabled.is_(True),
                TrackedCompany.status == WatchStatus.CONFIRMED,
            )
        )
    )
    if not tracked:
        return []

    counts = dict(
        db.execute(
            select(ArticleCompany.normalized_name, func.count(ArticleCompany.id))
            .join(Match, Match.article_id == ArticleCompany.article_id)
            .where(Match.user_id == user.id, Match.matched_at >= since)
            .group_by(ArticleCompany.normalized_name)
        ).all()
    )

    pairs = [(company, counts.get(company.normalized_name, 0)) for company in tracked]
    pairs.sort(key=lambda pair: (-pair[1], pair[0].name))
    return pairs[:limit]


def recent_figures(
    db: Session, user: User, since: dt.datetime, limit: int = 6
) -> list[ExtractedFact]:
    """The numbers from articles this user was shown.

    Every one of these was checked against the article it came from before it
    was stored, which is what makes it safe to put on a dashboard.
    """
    return list(
        db.scalars(
            select(ExtractedFact)
            .join(Match, Match.article_id == ExtractedFact.article_id)
            .join(Article, Article.id == ExtractedFact.article_id)
            .where(
                Match.user_id == user.id,
                Match.matched_at >= since,
                ExtractedFact.magnitude.is_not(None),
            )
            .order_by(Article.published_at.desc().nullslast())
            .limit(limit)
        )
    )


def browse(
    db: Session,
    user: User,
    topic: str | None = None,
    urgency: str | None = None,
    unread_only: bool = False,
    bookmarked_only: bool = False,
    search: str | None = None,
    offset: int = 0,
    limit: int = PAGE_SIZE,
    since: dt.datetime | None = None,
    with_facts: bool = False,
) -> tuple[list[FeedItem], int]:
    """The alerts page. Returns the page and the total.

    `since` is part of the query, not something a caller applies to the
    page afterwards. Two callers did exactly that and both were wrong in
    the same way: the total they showed was all-time while the list was
    the newest N cut down, so a 30-day window could say "57 tenders" over
    four items, and the market brief's window selector changed nothing
    once a reader had more than thirty matches.

    `with_facts` loads each article's figures in one extra query rather
    than one per article; the brief reads them for every item.
    """
    conditions = []

    if since is not None:
        # An undated article is kept rather than dropped: the date is the
        # publisher's and may be missing, and the match is still real.
        conditions.append(
            (Article.published_at >= since) | Article.published_at.is_(None)
        )

    if topic:
        try:
            chosen = Topic(topic)
            # effective_topic is a property, so the filter has to express the
            # override rule itself: the admin's correction, else the model's.
            conditions.append(
                (Article.override_topic == chosen)
                | and_(Article.override_topic.is_(None), Article.topic == chosen)
            )
        except ValueError:
            pass

    if urgency:
        try:
            chosen = Urgency(urgency)
            conditions.append(
                (Article.override_urgency == chosen)
                | and_(Article.override_urgency.is_(None), Article.urgency == chosen)
            )
        except ValueError:
            pass

    if unread_only:
        conditions.append(Match.read_at.is_(None))
    if bookmarked_only:
        conditions.append(Match.bookmarked_at.is_not(None))
    if search and search.strip():
        term = f"%{escape_like(search.strip())}%"
        conditions.append(
            Article.title.ilike(term, escape="\\") | Article.summary.ilike(term, escape="\\")
        )

    # What the reader muted stays out of the feed, including items matched
    # before the mute (app/users/relevance.py).
    from app.users import relevance

    conditions.extend(relevance.feed_conditions(user.id))

    total = (
        db.scalar(
            select(func.count(Match.id))
            .join(Article, Match.article_id == Article.id)
            .where(Match.user_id == user.id, *conditions)
        )
        or 0
    )

    query = _base(user.id).where(*conditions)
    if with_facts:
        query = query.options(selectinload(Article.facts))
    rows = db.execute(
        query
        .order_by(Article.published_at.desc().nullslast(), Match.matched_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    return _items(rows), total


def one(db: Session, user: User, article_id: int) -> FeedItem | None:
    """One alert, if it belongs to this user.

    Returning None for "exists but is not yours" is deliberate: the page then
    says the same thing it says for an id that never existed, so the feed
    cannot be used to find out which articles other people were sent.
    """
    row = db.execute(_base(user.id).where(Article.id == article_id)).first()
    if row is None:
        return None
    match, article = row
    return FeedItem(match=match, article=article)


def mark_read(db: Session, item: FeedItem) -> None:
    if item.match.read_at is None:
        item.match.read_at = dt.datetime.now(dt.UTC)
        db.commit()


def toggle_bookmark(db: Session, item: FeedItem) -> bool:
    item.match.bookmarked_at = (
        None if item.match.bookmarked_at else dt.datetime.now(dt.UTC)
    )
    db.commit()
    return item.match.bookmarked_at is not None


def unread_count(db: Session, user: User) -> int:
    return (
        db.scalar(
            select(func.count(Match.id)).where(
                Match.user_id == user.id, Match.read_at.is_(None)
            )
        )
        or 0
    )


def greeting(when: dt.datetime | None = None) -> str:
    local = (when or dt.datetime.now(dt.UTC)).astimezone(get_settings().tz)
    if local.hour < 12:
        return "Good morning"
    if local.hour < 17:
        return "Good afternoon"
    return "Good evening"


def explain_match(match) -> str:
    """Why this article reached this reader, in words they can act on.

    In Python rather than in the template because it is shown on more than one
    page, because it is worth a test, and because a `.get(..., 'it matched
    your settings')` buried in Jinja is exactly where a new match reason goes
    unnoticed and every alert starts explaining itself with the fallback.

    The wording is deliberately second person and specific. "This is about
    cement, which you buy" is an explanation; "matched: dependency" is a log
    line.
    """
    value = match.matched_value or ""
    reason = getattr(match.reason, "value", match.reason)
    if reason == "company":
        # "Lucky Cement, your supplier", from the relationship the reader chose.
        from app.users.relationships import company_reason

        return company_reason(match)
    return {
        "company": f"you track {value}",
        "dependency": f"it is about {value}, which you buy",
        "city": f"it affects {value}, where you operate",
        "industry": f"it affects {value.lower()}, which is your sector",
        "keyword": f"you asked us to watch for “{value}”",
        "topic": f"you follow {value}",
        "saved_search": "it matches your saved search",
    }.get(reason, "it matched your settings")

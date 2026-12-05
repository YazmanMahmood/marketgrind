"""Deciding which articles reach which users.

Four ways an article can match somebody:

  topic    they follow fuel, and this is about fuel
  company  they track Lucky Cement, and Lucky Cement is named in it
  city     they are in Lahore, and this is a road closure in Lahore
  search   a saved search with alerts turned on (Phase 11)

The reason is stored with every match, because the interface shows it.
"Matched: you track Lucky Cement" is worth far more than an unexplained item
in a feed, and it is also how a user works out which of their settings is
making too much noise.

Two rules shape the code:

**A match is created once.** `matches` has a unique constraint on
(user_id, article_id), so an article that matches a user on three different
grounds produces one row, not three. The first reason found wins, in the order
above -- a company match is more specific than a topic match and makes the
better explanation.

**Only relevant articles match.** An article the model judged irrelevant, or
that the pre-filter dropped, never reaches anybody. An admin's correction
overrides the model, which is what `effective_relevant` is for.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.logging import get_logger
from app.models.content import Article, ArticleCity, ArticleCompany
from app.models.enums import AnalysisStatus, MatchReason, PipelineStage
from app.models.matching import Match
from app.models.monitoring import PipelineEvent
from app.models.user import TrackedCompany, User, UserCity, UserTopic
from app.sources.normalize import normalize_company

log = get_logger("matching")

#: How far back a matching pass looks. A run that fell over at the weekend
#: should catch up on Monday; one that looks back a month would re-match
#: things users have already been shown and then discarded.
MATCH_WINDOW = dt.timedelta(days=2)


@dataclass
class MatchStats:
    articles_considered: int = 0
    users_considered: int = 0
    matches_created: int = 0
    already_matched: int = 0
    by_reason: dict[str, int] = field(default_factory=dict)

    def record(self, reason: MatchReason) -> None:
        self.matches_created += 1
        key = reason.value
        self.by_reason[key] = self.by_reason.get(key, 0) + 1

    def summary_line(self) -> str:
        reasons = ", ".join(f"{name} {count}" for name, count in sorted(self.by_reason.items()))
        return (
            f"{self.articles_considered} articles x {self.users_considered} users -> "
            f"{self.matches_created} new matches"
            + (f" ({reasons})" if reasons else "")
        )


@dataclass
class UserInterests:
    """One user's settings, loaded once and reused for every article.

    Built per user rather than queried per article: a matching pass is
    hundreds of articles against dozens of users, and doing it the other way
    round is thousands of round trips to answer the same questions.
    """

    user_id: int
    topics: set[str] = field(default_factory=set)
    cities: set[str] = field(default_factory=set)
    #: normalised company name -> the name the user typed, which is what the
    #: explanation shows. They wrote "Lucky Cement"; telling them we matched
    #: "lucky" would be worse than useless.
    companies: dict[str, str] = field(default_factory=dict)

    @property
    def follows_anything(self) -> bool:
        return bool(self.topics or self.cities or self.companies)


def load_interests(db: Session, user: User) -> UserInterests:
    interests = UserInterests(user_id=user.id)

    interests.topics = {
        row.topic.value
        for row in db.scalars(select(UserTopic).where(UserTopic.user_id == user.id))
    }
    interests.cities = {
        row.city.strip().lower()
        for row in db.scalars(select(UserCity).where(UserCity.user_id == user.id))
        if row.city
    }

    tracked = db.scalars(
        select(TrackedCompany).where(
            TrackedCompany.user_id == user.id, TrackedCompany.enabled.is_(True)
        )
    ).all()
    for company in tracked:
        interests.companies[company.normalized_name] = company.name
        # Aliases exist because Pakistani outlets are inconsistent about
        # company names: "Lucky Cement", "Lucky Cement Limited" and "LUCK"
        # are one company.
        for alias in company.aliases:
            interests.companies[alias.normalized_alias] = company.name

    return interests


def reason_for(
    article: Article,
    interests: UserInterests,
    article_companies: set[str],
    article_cities: set[str],
) -> tuple[MatchReason, str] | None:
    """Why this article matches this user, or None.

    Most specific first. A company match explains itself better than "you
    follow the fuel topic", so it wins when both are true.
    """
    overlap = article_companies & set(interests.companies)
    if overlap:
        # Deterministic rather than arbitrary, so two runs explain a match the
        # same way.
        chosen = sorted(overlap)[0]
        return MatchReason.COMPANY, interests.companies[chosen]

    city_overlap = article_cities & interests.cities
    if city_overlap:
        return MatchReason.CITY, sorted(city_overlap)[0].title()

    topic = article.effective_topic
    if topic and topic.value in interests.topics:
        return MatchReason.TOPIC, topic.value.replace("_", " ")

    return None


def matchable_articles(db: Session, since: dt.datetime | None = None) -> list[Article]:
    """Analysed, relevant articles that have not been matched yet.

    `match_attempted_at` is what stops a second pass redoing the work. It is
    set even when an article matched nobody, because "nobody wanted this" is a
    conclusion worth keeping rather than recomputing every five minutes.
    """
    cutoff = since or (dt.datetime.now(dt.UTC) - MATCH_WINDOW)
    return list(
        db.scalars(
            select(Article)
            .where(
                Article.analysis_status == AnalysisStatus.DONE,
                Article.fetched_at >= cutoff,
                Article.match_attempted_at.is_(None),
            )
            .order_by(Article.published_at.desc().nullslast())
        )
    )


def active_users(db: Session) -> list[User]:
    """Users who can receive anything at all.

    Suppressed accounts are excluded here rather than at send time, so that a
    user who has unsubscribed stops accumulating matches they will never be
    shown -- and the match table does not fill up with them.
    """
    return list(
        db.scalars(
            select(User).where(
                User.is_active.is_(True),
                User.email_suppressed_at.is_(None),
            )
        )
    )


def entities_of(db: Session, article: Article) -> tuple[set[str], set[str]]:
    """The normalised companies and lowercased cities named in an article."""
    companies = {
        normalize_company(row.name)
        for row in db.scalars(
            select(ArticleCompany).where(ArticleCompany.article_id == article.id)
        )
    }
    cities = {
        row.city.strip().lower()
        for row in db.scalars(select(ArticleCity).where(ArticleCity.article_id == article.id))
        if row.city
    }
    return {c for c in companies if c}, cities


def run_matching(db: Session, limit: int = 500) -> MatchStats:
    """Match every unmatched article against every active user."""
    stats = MatchStats()
    now = dt.datetime.now(dt.UTC)

    articles = matchable_articles(db)[:limit]
    if not articles:
        log.info("nothing to match")
        return stats

    users = active_users(db)
    interests = [load_interests(db, user) for user in users]
    interests = [item for item in interests if item.follows_anything]

    stats.articles_considered = len(articles)
    stats.users_considered = len(interests)

    for article in articles:
        # An article is marked attempted whatever happens below, including
        # when it matches nobody and when every insert is a duplicate.
        article.match_attempted_at = now

        if not article.effective_relevant:
            continue

        article_companies, article_cities = entities_of(db, article)

        for item in interests:
            outcome = reason_for(article, item, article_companies, article_cities)
            if outcome is None:
                continue

            reason, value = outcome
            # ON CONFLICT DO NOTHING rather than a SELECT first: the database
            # already enforces one match per user per article, and asking it
            # to decide is both faster and free of the race a check-then-insert
            # has when two workers run at once.
            result = db.execute(
                insert(Match)
                .values(
                    user_id=item.user_id,
                    article_id=article.id,
                    reason=reason,
                    matched_value=value[:200],
                    matched_at=now,
                )
                .on_conflict_do_nothing(constraint="uq_matches_user_article")
            )
            if result.rowcount:
                stats.record(reason)
            else:
                stats.already_matched += 1

    db.add(
        PipelineEvent(
            run_id=f"match-{now:%Y%m%d%H%M%S}",
            stage=PipelineStage.MATCHED,
            count=stats.matches_created,
            occurred_at=now,
            detail={
                "articles": stats.articles_considered,
                "users": stats.users_considered,
                "already_matched": stats.already_matched,
                "by_reason": stats.by_reason,
            },
        )
    )
    db.commit()

    log.info("matching finished", extra={"result": stats.summary_line()})
    return stats


def pending_matches(db: Session, user_id: int, limit: int = 50) -> list[Match]:
    """Matches this user has not been emailed about yet, newest first."""
    return list(
        db.scalars(
            select(Match)
            .where(Match.user_id == user_id, Match.notified_at.is_(None))
            .order_by(Match.matched_at.desc())
            .limit(limit)
        )
    )

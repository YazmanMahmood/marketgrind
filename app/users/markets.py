"""Each industry's market, as what the reporting actually carried.

An industry in `app/business/industries.py` is defined by the topics it
follows and the commodities it buys. This module counts, per industry and
per window, how much of the collected reporting landed on those topics,
how much of it was marked urgent, the latest of it, and the printed figures
for those commodities -- the facts ledger narrowed to one trade.

Nothing is scored. A market with three articles and one urgent is shown as
three and one; a model writing "sentiment is cautious" over that would be
an opinion dressed as a reading. The reader's own industry is marked so
the page can open on it.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.business.industries import INDUSTRIES, Industry
from app.models.content import Article
from app.models.enums import Urgency
from app.models.user import User
from app.users import facts as facts_module

WINDOW_CHOICES = (30, 90, 180, 365)
DEFAULT_WINDOW = 90
LATEST = 6


@dataclass
class TopicCount:
    topic: str
    count: int = 0
    urgent: int = 0


@dataclass
class Headline:
    article_id: int
    title: str
    source_name: str | None
    published_at: dt.datetime | None
    topic: str | None
    urgency: str | None


@dataclass
class Market:
    slug: str
    label: str
    mine: bool = False
    article_count: int = 0
    urgent_count: int = 0
    topics: list[TopicCount] = field(default_factory=list)
    latest: list[Headline] = field(default_factory=list)
    commodities: list = field(default_factory=list)


def window_for(days: int | None) -> int:
    return days if days in WINDOW_CHOICES else DEFAULT_WINDOW


def reader_industry(user: User) -> str | None:
    profile = getattr(user, "profile", None)
    return profile.industry if profile is not None and profile.industry else None


def _market_for(industry: Industry, articles: list[Article], summaries, mine: bool) -> Market:
    market = Market(slug=industry.slug, label=industry.label, mine=mine)
    wanted = set(industry.topics)
    by_topic: dict[str, TopicCount] = {}

    for article in articles:
        topic = article.effective_topic
        if topic is None or topic not in wanted:
            continue
        urgent = article.effective_urgency is Urgency.HIGH
        market.article_count += 1
        market.urgent_count += int(urgent)
        row = by_topic.setdefault(topic.value, TopicCount(topic=topic.value))
        row.count += 1
        row.urgent += int(urgent)
        if len(market.latest) < LATEST:
            market.latest.append(
                Headline(
                    article_id=article.id,
                    title=article.display_title,
                    source_name=article.source.name if article.source else None,
                    published_at=article.published_at,
                    topic=topic.value,
                    urgency=article.effective_urgency.value if article.effective_urgency else None,
                )
            )

    market.topics = sorted(by_topic.values(), key=lambda row: -row.count)
    bought = set(industry.commodities)
    market.commodities = [summary for summary in summaries if summary.commodity in bought]
    return market


def overview(db: Session, user: User, days: int = DEFAULT_WINDOW) -> list[Market]:
    """Every industry, the reader's first, each with its window's counts."""
    since = dt.datetime.now(dt.UTC) - dt.timedelta(days=days)
    articles = list(
        db.scalars(
            select(Article)
            .options(joinedload(Article.source))
            .where(Article.published_at >= since)
            .order_by(Article.published_at.desc().nullslast())
        )
    )
    from app.business.dependencies import markets_of

    summaries = facts_module.summaries(db, days=days, markets=markets_of(user))
    mine = reader_industry(user)

    markets = [
        _market_for(industry, articles, summaries, mine=industry.slug == mine)
        for industry in INDUSTRIES
    ]
    return sorted(markets, key=lambda market: (not market.mine, -market.article_count, market.label))

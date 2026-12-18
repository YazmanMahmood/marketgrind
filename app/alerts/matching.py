"""Deciding which articles reach which users.

Ways an article can match somebody:

  company     they track Lucky Cement, and Lucky Cement is named in it
  dependency  it names something they buy -- cement, for a builder
  city        they are in Lahore, and this is a road closure in Lahore
  industry    it is about their sector, as the model labelled it
  keyword     it matches a term they asked us to watch
  topic       they follow fuel, and this is about fuel
  search      a saved search with alerts turned on (Phase 11)

The reason is stored with every match, because the interface shows it.
"Matched: you track Lucky Cement" is worth far more than an unexplained item
in a feed, and it is also how a user works out which of their settings is
making too much noise.

**Dependency and industry are what make the feed personal.** Before they
existed, matching asked only "did this reader tick this topic", so a haulier
and a cement importer who had both ticked "commodity prices" received
byte-identical feeds -- and the industry question at sign-up bought them
nothing. The model already labels every article with the sectors it affects
and the commodities it names; neither was ever compared against the reader's
own trade. `app/business/industries.py` is that comparison.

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
import re
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.analysis import refresh
from app.logging import get_logger
from app.models.content import (
    Article,
    ArticleCity,
    ArticleCompany,
    ArticleIndustry,
    ExtractedFact,
)
from app.models.enums import (
    AnalysisStatus,
    EventType,
    MatchReason,
    PipelineStage,
    Topic,
    Urgency,
    WatchStatus,
)
from app.models.matching import Match
from app.models.monitoring import PipelineEvent
from app.models.source import Source
from app.models.user import TrackedCompany, User, UserCity, UserTopic
from app.sources.normalize import normalize_company

log = get_logger("matching")

#: How far back a matching pass looks. A run that fell over at the weekend
#: should catch up on Monday; one that looks back a month would re-match
#: things users have already been shown and then discarded.
MATCH_WINDOW = dt.timedelta(days=2)

#: How far back a brand-new account's first feed reaches.
#:
#: Longer than MATCH_WINDOW, and for the opposite reason. The window above is
#: about not redoing work; this one is about a reader's first impression. An
#: account that finishes onboarding and lands on an empty overview has been
#: told, in the only way that counts, that there is nothing here -- and the
#: articles that would have answered them were collected last week and are
#: already marked attempted.
#:
#: A month is enough for the feed to look alive without burying them, and it
#: roughly matches how far the impact and dependency panels already look
#: back. Everything collected would be fuller and worse: old news presented
#: as "what moved" is misleading.
BACKFILL_WINDOW = dt.timedelta(days=30)


@dataclass
class MatchStats:
    articles_considered: int = 0
    users_considered: int = 0
    matches_created: int = 0
    already_matched: int = 0
    by_reason: dict[str, int] = field(default_factory=dict)
    #: Readers whose cached briefs were dropped because an urgent story
    #: landed on their companies or materials (app/analysis/refresh.py).
    briefs_invalidated: int = 0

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
    #: The market the reader is in. An article reaches them only from a
    #: source reporting on that market: a Saudi repo rate is not a
    #: Faisalabad mill's news, and a NEPRA tariff is not a Riyadh
    #: contractor's, however many topics they share.
    country: str = "PK"
    #: Every market they follow: their own plus the ones they sell into or
    #: buy from. An exporter to the UAE wants Emirati news too.
    markets: frozenset[str] = frozenset({"PK"})
    topics: set[str] = field(default_factory=set)
    cities: set[str] = field(default_factory=set)
    #: normalised company name -> the name the user typed, which is what the
    #: explanation shows. They wrote "Lucky Cement"; telling them we matched
    #: "lucky" would be worse than useless.
    companies: dict[str, str] = field(default_factory=dict)
    #: What this business buys and which sector is its own, from
    #: app/business/industries.py plus whatever they told us.
    dependencies: object | None = None
    #: What the reader muted, and the rules their own feedback turned down
    #: (app/users/relevance.py).
    mutes: object | None = None
    turned_down: frozenset = frozenset()

    @property
    def follows_anything(self) -> bool:
        """Whether there is any basis at all for sending this user something.

        A finished profile counts, even with nothing ticked. Somebody who told
        us they run a haulage firm has said plenty about what matters to them,
        and answering a form only to receive nothing is the worst first week
        this product could offer.
        """
        if self.topics or self.cities or self.companies:
            return True
        return bool(self.dependencies and self.dependencies.commodities)


def load_interests(db: Session, user: User) -> UserInterests:
    from app.business.industries import dependencies_for

    from app import countries

    interests = UserInterests(user_id=user.id)
    interests.dependencies = dependencies_for(user.profile)
    interests.country = countries.by_code(
        user.profile.country if user.profile else None
    ).code
    interests.markets = frozenset(
        user.profile.market_codes if user.profile else (interests.country,)
    ) or frozenset({interests.country})

    interests.topics = {
        row.topic.value
        for row in db.scalars(select(UserTopic).where(UserTopic.user_id == user.id))
    }
    interests.cities = {
        row.city.strip().lower()
        for row in db.scalars(select(UserCity).where(UserCity.user_id == user.id))
        if row.city
    }

    # Confirmed only. A suggestion is a question the product is asking;
    # matching on it would mean "you track Nishat Mills" reaching a reader
    # who never said so -- which is what happened to the first account
    # driven through onboarding on 2026-12-09, with four model-suggested
    # names feeding its alerts. `timeline.watched_companies` has the same
    # rule for the same reason.
    tracked = db.scalars(
        select(TrackedCompany).where(
            TrackedCompany.user_id == user.id,
            TrackedCompany.enabled.is_(True),
            TrackedCompany.status == WatchStatus.CONFIRMED,
        )
    ).all()
    for company in tracked:
        interests.companies[company.normalized_name] = company.name
        # Aliases exist because Pakistani outlets are inconsistent about
        # company names: "Lucky Cement", "Lucky Cement Limited" and "LUCK"
        # are one company.
        for alias in company.aliases:
            interests.companies[alias.normalized_alias] = company.name

    from app.users import relevance

    interests.mutes = relevance.mutes_for(db, user.id)
    interests.turned_down = frozenset(relevance.turned_down(db, user.id))
    return interests


#: The topics and event kinds that are *about a place*: something closed,
#: stopped or was blocked somewhere. A tariff ruling or a bank merger has a
#: dateline, not a location, and reaches a reader through its topic or not
#: at all.
LOCAL_TOPICS = frozenset({Topic.ROAD_CLOSURE_PROTEST, Topic.SUPPLY_DISRUPTION})
LOCAL_EVENTS = frozenset({EventType.PROTEST_CLOSURE, EventType.SUPPLY_DISRUPTION})


def _is_local_event(article: Article) -> bool:
    """Whether this article is the kind the city rule exists for."""
    if article.effective_topic in LOCAL_TOPICS:
        return True
    return getattr(article, "event_type", None) in LOCAL_EVENTS


def reason_for(
    article: Article,
    interests: UserInterests,
    article_companies: set[str],
    article_cities: set[str],
    article_commodities: set[str] | None = None,
    article_labels: set[str] | None = None,
) -> tuple[MatchReason, str] | None:
    """Why this article matches this user, or None -- after what the reader
    muted and the rules their feedback turned down (app/users/relevance.py)."""
    from app.users.relevance import is_muted

    if is_muted(interests.mutes, article, article_companies):
        return None
    outcome = _reason_for(
        article, interests, article_companies, article_cities, article_commodities, article_labels
    )
    if outcome is not None and outcome[0] in interests.turned_down:
        return None
    return outcome


def _reason_for(
    article: Article,
    interests: UserInterests,
    article_companies: set[str],
    article_cities: set[str],
    article_commodities: set[str] | None = None,
    article_labels: set[str] | None = None,
) -> tuple[MatchReason, str] | None:
    """Why this article matches this user, or None.

    Most specific first, and "specific" means *how well the reason explains
    itself to the reader*. "You track Lucky Cement" is unanswerable. "Cement,
    which you buy" is nearly as good. "You follow commodity prices" is the
    weakest of the three and so comes last -- it is the reason that tells a
    reader least about why this particular article reached them.
    """
    overlap = article_companies & set(interests.companies)
    if overlap:
        # Deterministic rather than arbitrary, so two runs explain a match the
        # same way.
        chosen = sorted(overlap)[0]
        return MatchReason.COMPANY, interests.companies[chosen]

    dependencies = interests.dependencies

    # Something they buy, named in the article. This is the match that makes a
    # cement price rise reach a builder and not a software house, however the
    # two of them have ticked their topics.
    if dependencies is not None:
        for commodity in sorted(article_commodities or ()):
            hit = dependencies.mentions_commodity(commodity)
            if hit:
                return MatchReason.DEPENDENCY, hit

    # A city only matters when something *happened* there. The settings page
    # promises "a closure, protest or disruption the article places in one of
    # your cities", and that is the rule. Without the topic test it matched
    # on the dateline alone: a textile firm in Faisalabad was sent a
    # microfinance bank's takeover, a coconut valuation ruling and a sermon on
    # Riba-free banking because each was filed from Karachi -- and a wheat
    # price story reached it through the Lahore dateline that the commodity
    # rule below would otherwise have stopped.
    city_overlap = article_cities & interests.cities
    if city_overlap and _is_local_event(article):
        return MatchReason.CITY, sorted(city_overlap)[0].title()

    # Their own sector, as the model labelled the article. "Construction
    # slows across Punjab" belongs to a builder whether or not it has a
    # topic. But the model labels a trade mission that lists nine sectors
    # with all nine, and "Ahsan eyes $1bn trade with Kazakhstan" reached a
    # textile mill as its own industry's news. A story with no topic that
    # name-checks a crowd of sectors is about none of them.
    labels = set(article_labels or ())
    name_check = article.effective_topic is Topic.OTHER and len(labels) > NAME_CHECK_LABELS
    if dependencies is not None and not name_check:
        for label in sorted(labels):
            if dependencies.covers_label(label):
                return MatchReason.INDUSTRY, dependencies.industry.label

    # A term they asked us to watch. Checked against the headline only: body
    # text wanders, and a keyword buried in paragraph nine is not what the
    # piece is about.
    #
    # Matched by the commodity rule, not as a bare substring: "tax" is not in
    # "taxi" and "gas" is not in "Vegas". A reader's own keywords are the
    # match they trust most, which makes a wrong one the most damaging.
    if dependencies is not None and dependencies.keywords:
        headline = (article.display_title or "").lower()
        words = set(re.findall(r"[a-z0-9]+", headline))
        for keyword in sorted(dependencies.keywords):
            if len(keyword) >= 3 and dependencies.names(keyword, headline, words):
                return MatchReason.KEYWORD, keyword

    topic = article.effective_topic

    # A commodity price article is about one thing: a commodity moved. If it
    # is not a commodity this reader buys, it tells them nothing.
    #
    # This reverses an earlier, deliberate decision, and the reversal is the
    # interesting part. The original rule let it through on the bare topic
    # and ranked it last, on the reasoning that the reader *had* ticked
    # "commodity prices" and the weak reason would push it down the feed
    # rather than lead with it. That is defensible and it was tested on
    # purpose.
    #
    # What it looked like in practice was "Cement prices up Rs30 a bag" in a
    # courier's feed, next to five weekly price-index reports. Ticking "Raw
    # material prices" is a reasonable thing to want and does not mean every
    # commodity in the country -- it means *their* raw materials. Ranked
    # last is still in the feed, and a feed carrying things a reader cannot
    # use is one they stop reading.
    #
    # The cost: a haulier who hauls cement no longer sees cement moves at
    # all. They can say so by adding cement to what they buy, which is the
    # answer this product gives everywhere else -- and unlike a topic tick,
    # it is a statement about their business rather than about a category.
    #
    # Only this topic. Fuel is deliberately left alone: a fuel move reaches
    # whoever moves anything, which is nearly everybody, and a haulier who
    # ticks it has asked for something real.
    if topic is Topic.COMMODITY_PRICES:
        return None

    if topic and topic.value in interests.topics:
        # A ticked topic is the weakest reason there is, so it carries two
        # extra tests. A low-urgency item -- a remittance figure, a bond
        # placement, a royalty dispute -- is not worth a reader's attention
        # on the strength of a topic alone. And a sector-specific topic
        # reaches a reader only when the article is about their sector or
        # about nobody's in particular: "Cash-only eateries face FBR
        # action" is tax news, and it reached a textile mill because the
        # mill had ticked tax, when the model had labelled it hospitality.
        # Fuel, the rupee, power tariffs and the policy rate are everybody's
        # costs, and pass whatever sector the story was filed under.
        if article.effective_urgency is Urgency.LOW:
            return None
        #
        # The sector test is for enforcement and company news, which are
        # aimed at somebody: a restaurant raid is not a mill's tax news. A
        # duty change or a policy change is law, and law reaches everyone
        # it covers whatever sector the reporter had in mind -- the US
        # tariff deal was labelled energy and minerals and matters most to
        # the exporters it never mentions.
        if (
            topic not in UNIVERSAL_TOPICS
            and article_labels
            and dependencies is not None
            and getattr(article, "event_type", None) not in LAW_EVENTS
            and not any(dependencies.covers_label(label) for label in article_labels)
        ):
            return None
        return MatchReason.TOPIC, topic.value.replace("_", " ")

    return None


#: More sector labels than this on a story with no topic means the story
#: is listing sectors, not reporting on one.
NAME_CHECK_LABELS = 2

#: `seed-demo` writes clearly-marked fictional articles so the interface
#: can be seen before real collection has run. They are for looking at,
#: not for reading: "DEMO: Rupee closes at 310.50" sat in a real account's
#: feed between two genuine closes 34 rupees apart.
DEMO_SOURCE_SLUG = "demo-source"

#: Kinds of event that are enacted over everyone they cover -- a duty, a
#: rate, a sanction, a tender, a price -- and so reach a reader on a topic
#: tick whatever sector the story was filed under. Everything else (an
#: enforcement action, a policy for one sector, a company's own news, a
#: statistic, a disruption at one site) is aimed at somebody, and reaches
#: a reader only when that somebody is them.
LAW_EVENTS = frozenset(
    {
        EventType.DUTY_CHANGE,
        EventType.RATE_DECISION,
        EventType.SANCTION,
        EventType.TENDER_NOTICE,
        EventType.PRICE_CHANGE,
    }
)

#: Topics that are a cost to every business, whatever sector the story
#: was filed under. Everything else is sector news and must name the
#: reader's sector, or no sector, to reach them on a topic tick.
UNIVERSAL_TOPICS = frozenset(
    {Topic.FUEL, Topic.EXCHANGE_RATE, Topic.ENERGY_TARIFFS, Topic.INTEREST_RATE_SBP}
)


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
            .join(Source, Source.id == Article.source_id)
            .where(
                Article.analysis_status == AnalysisStatus.DONE,
                Article.fetched_at >= cutoff,
                Article.match_attempted_at.is_(None),
                Source.slug != DEMO_SOURCE_SLUG,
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


def entities_of(
    db: Session, article: Article
) -> tuple[set[str], set[str], set[str], set[str]]:
    """Everything named in an article that a reader could be matched on.

    Companies, cities, the commodities the figures are about, and the sectors
    the model said it affects. The last two were already being written on
    every article and read by nobody.
    """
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
    commodities = {
        row.commodity.strip().lower()
        for row in db.scalars(
            select(ExtractedFact).where(ExtractedFact.article_id == article.id)
        )
        if row.commodity
    }
    labels = {
        row.industry.strip().lower()
        for row in db.scalars(
            select(ArticleIndustry).where(ArticleIndustry.article_id == article.id)
        )
        if row.industry
    }
    return {c for c in companies if c}, cities, commodities, labels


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
    market_of = dict(db.execute(select(Source.id, Source.country)).all())
    # Readers for whom this pass is a reason to rewrite their briefs.
    stale_briefs: set[int] = set()

    for article in articles:
        # An article is marked attempted whatever happens below, including
        # when it matches nobody and when every insert is a duplicate.
        article.match_attempted_at = now

        if not article.effective_relevant:
            continue

        companies, cities, commodities, labels = entities_of(db, article)
        market = market_of.get(article.source_id, "PK")

        for item in interests:
            if market not in item.markets:
                continue
            outcome = reason_for(
                article, item, companies, cities, commodities, labels
            )
            if outcome is None:
                continue

            reason, value = outcome
            # ON CONFLICT DO NOTHING rather than a SELECT first: the database
            # already enforces one match per user per article, and asking it
            # to decide is both faster and free of the race a check-then-insert
            # has when two workers run at once.
            # RETURNING for the same reason as above: this driver reports a
            # rowcount of 1 for a row ON CONFLICT skipped, so the split
            # between "created" and "already matched" in the pipeline stats
            # was wrong in the admin portal -- every duplicate counted as new.
            # The data was always right; only the count was not.
            inserted = db.execute(
                insert(Match)
                .values(
                    user_id=item.user_id,
                    article_id=article.id,
                    reason=reason,
                    matched_value=value[:200],
                    matched_at=now,
                )
                .on_conflict_do_nothing(constraint="uq_matches_user_article")
                .returning(Match.id)
            ).scalar()
            if inserted is not None:
                stats.record(reason)
                if refresh.should_invalidate(article, reason):
                    stale_briefs.add(item.user_id)
            else:
                stats.already_matched += 1

    # After the loop, once per reader, under the six-hour rule.
    if stale_briefs:
        stats.briefs_invalidated = refresh.invalidate_for(db, sorted(stale_briefs), now)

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
                "briefs_invalidated": stats.briefs_invalidated,
            },
        )
    )
    db.commit()

    log.info("matching finished", extra={"result": stats.summary_line()})
    return stats


def match_for_user(
    db: Session,
    user: User,
    since: dt.datetime | None = None,
    limit: int = 500,
) -> int:
    """Match recent articles against one user. Returns how many were created.

    This exists because `match_attempted_at` is a *global* flag. It means
    "this article has been offered to everybody who existed when it was
    collected", which is exactly right for a nightly pass and exactly wrong
    for somebody who signed up this morning: every article older than their
    account is permanently invisible to them, and their feed is empty on the
    day they are most likely to decide whether this product is worth
    anything.

    So this ignores that flag and asks a narrower question -- what, in the
    last month, would have reached *this* reader -- against the labels the
    model already wrote. No model call, no network, nothing that cannot run
    while somebody waits.

    **It deliberately does not set `match_attempted_at`.** Setting it would
    tell the nightly pass that these articles have been shown to everyone,
    and every other user would silently stop receiving them. The flag belongs
    to the global pass and only the global pass may write it.

    Safe to run repeatedly. The unique constraint on (user, article) makes a
    second run insert nothing, which is what lets this be called whenever a
    profile changes rather than only once.
    """
    interests = load_interests(db, user)
    if not interests.follows_anything:
        return 0

    cutoff = since or (dt.datetime.now(dt.UTC) - BACKFILL_WINDOW)
    articles = list(
        db.scalars(
            select(Article)
            .join(Source, Source.id == Article.source_id)
            .where(
                Article.analysis_status == AnalysisStatus.DONE,
                Article.fetched_at >= cutoff,
                Source.slug != DEMO_SOURCE_SLUG,
                Source.country.in_(sorted(interests.markets)),
            )
            .order_by(Article.published_at.desc().nullslast())
            .limit(limit)
        )
    )
    if not articles:
        return 0

    now = dt.datetime.now(dt.UTC)
    created = 0

    for article in articles:
        if not article.effective_relevant:
            continue

        companies, cities, commodities, labels = entities_of(db, article)
        outcome = reason_for(article, interests, companies, cities, commodities, labels)
        if outcome is None:
            continue

        reason, value = outcome
        # RETURNING, not rowcount. `ON CONFLICT DO NOTHING` still reports a
        # rowcount of 1 for a row it skipped on this driver, so counting that
        # way told a returning reader that eighteen new items had arrived
        # every time they saved a form. RETURNING yields a row only for an
        # insert that actually happened.
        inserted = db.execute(
            insert(Match)
            .values(
                user_id=user.id,
                article_id=article.id,
                reason=reason,
                matched_value=value[:200],
                matched_at=now,
            )
            .on_conflict_do_nothing(constraint="uq_matches_user_article")
            .returning(Match.id)
        ).scalar()
        if inserted is not None:
            created += 1

    db.commit()
    # Not "created": that is a LogRecord attribute (the timestamp), and
    # logging raises KeyError rather than overwrite it. This log line turned
    # every settings save into a 500 until the key was renamed.
    log.info(
        "backfilled one reader",
        extra={"user_id": user.id, "considered": len(articles), "stored": created},
    )
    return created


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

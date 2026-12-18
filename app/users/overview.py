"""What the overview page shows, and where each number comes from.

Every figure on this page is counted or computed from a row some part of the
system actually wrote. There is no sampling, no placeholder and no "typical
for your industry". When we have nothing, the page says so -- an empty state
that explains what is missing is more useful than a chart of invented data,
and far more honest.

The page answers five questions in order, and the module is laid out the same
way:

    what changed            `indicators` -- the figures, as a series over time
    does it affect me       `risks` and `opportunities`, ranked by this
                            business's own dependencies
    what could it cost      the impact estimates, already computed in
                            app/impact/ and only gathered here
    who is moving           `competitor_moves`
    what should I do        carried on each risk, from the estimate

Ranking is ordinary arithmetic over fields the pipeline already stores, not a
model call. A dashboard that asks a language model what matters would be slow,
expensive, different on every refresh, and impossible to explain to the person
reading it.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.business.industries import Dependencies, dependencies_for
from app.countries import DEFAULT_CURRENCY
from app.models.content import Article, ArticleCompany, ExtractedFact
from app.impact.profile import can_price
from app.models.enums import MatchReason, Topic, Urgency, WatchStatus
from app.models.impact import ImpactEstimate
from app.models.matching import Match
from app.models.user import TrackedCompany, User

#: How far back the overview looks. Long enough that a quiet Tuesday is not an
#: empty page, short enough that nothing here is stale news.
WINDOW = dt.timedelta(days=7)

#: How far back a trend line reaches. A price series needs enough points to
#: have a shape; fewer than two is a dot, and we say so rather than drawing it.
TREND_WINDOW = dt.timedelta(days=90)

#: Names that mean the same commodity. The model writes what the article
#: wrote, so one fuel revision arrives as "diesel", "high speed diesel" and
#: "hsd" -- and charting those as three lines tells a reader they depend on
#: three things when they depend on one. The canonical name is the one a
#: business owner would use.
COMMODITY_ALIASES: dict[str, str] = {
    "high speed diesel": "diesel",
    "high-speed diesel": "diesel",
    "hsd": "diesel",
    "light diesel": "diesel",
    "motor spirit": "petrol",
    "ms": "petrol",
    "usd pkr": "usd/pkr",
    "usd_pkr": "usd/pkr",
    "pkr per usd": "usd/pkr",
    "dollar": "usd/pkr",
    "interbank rate": "usd/pkr",
    "policy rate": "policy rate",
    "discount rate": "policy rate",
}


def canonical_commodity(name: str | None) -> str:
    """One name per thing, so one thing gets one chart."""
    key = (name or "").strip().lower().replace("_", " ")
    return COMMODITY_ALIASES.get(key, key)


#: The reasons that mean "this is about *your* business" rather than "you
#: subscribed to this". Used to rank, and to explain the ranking.
SPECIFIC_REASONS = frozenset(
    {MatchReason.COMPANY, MatchReason.DEPENDENCY, MatchReason.INDUSTRY, MatchReason.CITY}
)


@dataclass
class Indicator:
    """One figure a business depends on, as a series over time.

    `points` are (date, value) in chronological order, straight from
    `extracted_facts` -- every one of them read out of an article and checked
    against its text before it was stored. A chart drawn from these is a chart
    of things that were printed somewhere.
    """

    commodity: str
    unit: str
    points: list[tuple[dt.date, float]] = field(default_factory=list)
    #: Why this business is shown this indicator at all.
    because: str = ""

    @property
    def latest(self) -> float | None:
        return self.points[-1][1] if self.points else None

    @property
    def first(self) -> float | None:
        return self.points[0][1] if self.points else None

    @property
    def change(self) -> float | None:
        """Fractional change across the series, or None if it has no shape."""
        if len(self.points) < 2 or not self.first:
            return None
        return (self.latest - self.first) / self.first

    @property
    def direction(self) -> str:
        change = self.change
        if change is None or abs(change) < 0.0001:
            return "unchanged"
        return "up" if change > 0 else "down"

    @property
    def plottable(self) -> bool:
        """Two points make a line. One makes a dot pretending to be a trend."""
        return len(self.points) >= 2

    @property
    def label(self) -> str:
        return self.commodity.replace("_", " ")


@dataclass
class Item:
    """One thing that happened, with why it matters to this reader."""

    article: Article
    match: Match
    estimate: ImpactEstimate | None = None
    score: float = 0.0
    #: The reading for this reader's segment, when the story has one that
    #: says something. The overview prints its first sentence.
    implication: object | None = None

    @property
    def is_opportunity(self) -> bool:
        """A saving, not a cost. Only ever claimed from a computed figure."""
        estimate = self.estimate
        if estimate is None or not estimate.estimated:
            return False
        low = estimate.impact_low_amount
        high = estimate.impact_high_amount
        if low is None or high is None:
            return False
        return float(low) + float(high) < 0

    @property
    def money(self) -> float | None:
        """The midpoint, for ranking only. Never shown: the card shows a range."""
        estimate = self.estimate
        if estimate is None or estimate.impact_low_amount is None:
            return None
        return (float(estimate.impact_low_amount) + float(estimate.impact_high_amount)) / 2

    @property
    def urgent(self) -> bool:
        return self.article.effective_urgency == Urgency.HIGH

    @property
    def specific(self) -> bool:
        """Matched on something about this business, not on a subscription."""
        return self.match.reason in SPECIFIC_REASONS


@dataclass
class Overview:
    """Everything the page needs, gathered once."""

    dependencies: Dependencies | None = None
    risks: list[Item] = field(default_factory=list)
    opportunities: list[Item] = field(default_factory=list)
    recent: list[Item] = field(default_factory=list)
    indicators: list[Indicator] = field(default_factory=list)
    competitor_moves: list[tuple[TrackedCompany, int, Article | None]] = field(
        default_factory=list
    )

    # -- the indicator row ---------------------------------------------------
    total_items: int = 0
    urgent_count: int = 0
    specific_count: int = 0
    #: One entry per day of the last fortnight, oldest first, on the
    #: reader's clock: (date, items matched, urgent, about the business).
    #: Counts of real matches, for the sparklines on Today; and the week
    #: before this one's totals, for the trend arrows.
    daily: list[tuple[dt.date, int, int, int]] = field(default_factory=list)
    previous_total: int = 0
    previous_urgent: int = 0
    previous_specific: int = 0
    priced_count: int = 0
    exposure_low: float = 0.0
    exposure_high: float = 0.0
    exposure_pct_low: float = 0.0
    exposure_pct_high: float = 0.0
    #: What the two exposure figures are denominated in. They are a sum over
    #: this user's estimates, so the currency belongs to the total rather than
    #: to whatever renders it -- a template reaching back to the profile for
    #: it would be deciding, in markup, what a number means.
    currency: str = DEFAULT_CURRENCY
    tracked_companies: int = 0
    #: True when we could price things but have not been told enough to try.
    #: Drives the one nudge on the page, because "nothing priced yet" without
    #: a way to fix it is a dead end rather than an empty state.
    can_price: bool = True

    @property
    def has_anything(self) -> bool:
        return bool(self.risks or self.opportunities or self.recent)

    @property
    def has_exposure(self) -> bool:
        return bool(self.exposure_low or self.exposure_high)


def _score(item: Item, dependencies: Dependencies | None) -> float:
    """How far up the page this belongs.

    Deliberately simple and deliberately explainable: a reader who asks why
    one card is above another deserves an answer, and "the model decided"
    is not one.

        a figure we could price      weighs most, and scales with the figure
        matched on their own trade   next
        high urgency                 next
        recency                      the tie-break

    Money dominates on purpose. Of two stories a business can only act on one,
    and the one worth thousands a month outranks the one that is merely new.
    """
    score = 0.0

    money = item.money
    if money is not None:
        # Logarithmic rather than linear: the difference between Rs 500 and
        # Rs 50,000 should matter far more than between Rs 1m and Rs 1.05m.
        magnitude = abs(money)
        score += 40.0 * min(1.0, (magnitude ** 0.5) / 400.0)
        if item.estimate and item.estimate.confidence:
            score += {"high": 10.0, "medium": 5.0, "low": 0.0}.get(
                item.estimate.confidence.value, 0.0
            )

    if item.specific:
        score += 25.0
    if item.urgent:
        score += 20.0

    published = item.article.published_at or item.article.fetched_at
    if published is not None:
        if published.tzinfo is None:
            published = published.replace(tzinfo=dt.UTC)
        hours = (dt.datetime.now(dt.UTC) - published).total_seconds() / 3600
        score += max(0.0, 12.0 - hours / 12.0)

    return score


def _why(item: Item) -> str:
    """The one line under a card saying why this reader is being shown it."""
    from app.users.feed import explain_match

    return explain_match(item.match)


def indicators_for(
    db: Session, dependencies: Dependencies, limit: int = 4
) -> list[Indicator]:
    """Price series for the things this business actually depends on.

    Only the reader's own dependencies, which is the difference between a
    dashboard and a terminal: a logistics company is shown diesel and the
    rupee, not the cement index. Built from `extracted_facts`, so every point
    is a figure that was printed in an article and verified against its text.
    """
    since = dt.datetime.now(dt.UTC) - TREND_WINDOW

    rows = db.execute(
        select(
            ExtractedFact.commodity,
            ExtractedFact.unit,
            ExtractedFact.new_value,
            ExtractedFact.effective_date,
            Article.published_at,
        )
        .join(Article, Article.id == ExtractedFact.article_id)
        .where(
            ExtractedFact.new_value.is_not(None),
            ExtractedFact.commodity.is_not(None),
            Article.published_at >= since,
        )
        .order_by(Article.published_at)
    ).all()

    series: dict[str, Indicator] = {}
    for commodity, unit, value, effective, published in rows:
        hit = dependencies.mentions_commodity(commodity)
        if not hit:
            continue
        key = canonical_commodity(commodity)
        indicator = series.get(key)
        if indicator is None:
            indicator = Indicator(
                commodity=key, unit=(unit or "").replace("_", " "), because=hit
            )
            series[key] = indicator
        when = effective or (published.date() if published else None)
        if when is not None:
            indicator.points.append((when, float(value)))

    for indicator in series.values():
        # One figure per day: several outlets reporting the same revision are
        # one price, and plotting all of them makes a flat line look busy.
        by_day: dict[dt.date, float] = {}
        for when, value in sorted(indicator.points):
            by_day[when] = value
        indicator.points = sorted(by_day.items())

    ordered = sorted(
        series.values(),
        key=lambda item: (not item.plottable, -len(item.points), item.commodity),
    )
    return ordered[:limit]


def competitor_moves(
    db: Session, user: User, since: dt.datetime, limit: int = 5
) -> list[tuple[TrackedCompany, int, Article | None]]:
    """Which tracked companies were in the news, and the latest story on each.

    Scoped through Match, so a reader is never told about a mention in an
    article they were not shown. Returns the company, how many times it was
    named, and the most recent article -- enough for a row, not a dossier.
    """
    tracked = list(
        db.scalars(
            select(TrackedCompany).where(
                TrackedCompany.user_id == user.id,
                TrackedCompany.enabled.is_(True),
                # "Companies you watch" listed four names the model had
                # suggested and nobody had agreed to, beside the words
                # "nothing is watched until you say so" one page earlier.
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

    latest = {
        name: article
        for name, article in db.execute(
            select(ArticleCompany.normalized_name, Article)
            .join(Article, Article.id == ArticleCompany.article_id)
            .join(Match, Match.article_id == Article.id)
            .where(Match.user_id == user.id, Match.matched_at >= since)
            .order_by(Article.published_at.desc().nullslast())
        ).all()
    }

    rows = [
        (company, counts.get(company.normalized_name, 0), latest.get(company.normalized_name))
        for company in tracked
    ]
    rows.sort(key=lambda row: (-row[1], row[0].name))
    return rows[:limit]


def distinct_changes(items: list[Item]) -> list[Item]:
    """One entry per real-world change, not per article reporting it.

    Three outlets covering the same OGRA revision produce three estimates of
    the same rupees. Adding them up would tell a reader their diesel bill
    moved three times as far as it did, which is the most expensive kind of
    wrong a figure on a dashboard can be.

    `story_id` is already the pipeline's answer to "these are the same event".
    Where an article never joined a story, the topic and the size of the
    figure stand in: two estimates of the same amount on the same topic in one
    week are one change reported twice.

    Where several articles describe one change, the largest figure is kept --
    the fullest account of it, and the conservative choice for a number a
    reader may budget against.
    """
    distinct: dict[object, Item] = {}
    for item in items:
        money = item.money
        if money is None:
            continue
        key = item.article.story_id or (item.article.effective_topic, round(money, 2))
        kept = distinct.get(key)
        if kept is None or abs(money) > abs(kept.money):
            distinct[key] = item
    return list(distinct.values())


#: How far back Today's sparklines reach: this week and the one before it.
DAILY_WINDOW = dt.timedelta(days=14)


def _fill_daily(db: Session, user: User, overview: "Overview") -> None:
    """Count this reader's matches per day for a fortnight, on their clock.

    A second, lighter query than the main one: two columns per match and
    no estimates. The days with nothing are kept as zeros, because a
    sparkline that skips quiet days draws a busier week than the reader had.
    """
    from app.timezones import zone_for

    zone = zone_for(user)
    now = dt.datetime.now(dt.UTC)
    rows = db.execute(
        select(Match, Article)
        .join(Article, Article.id == Match.article_id)
        .where(Match.user_id == user.id, Match.matched_at >= now - DAILY_WINDOW)
    ).all()

    today = now.astimezone(zone).date()
    days = [today - dt.timedelta(days=offset) for offset in range(13, -1, -1)]
    buckets = {day: [0, 0, 0] for day in days}
    for match, article in rows:
        item = Item(article=article, match=match, estimate=None)
        day = match.matched_at.astimezone(zone).date()
        if day not in buckets:
            continue
        buckets[day][0] += 1
        buckets[day][1] += int(item.urgent)
        buckets[day][2] += int(item.specific)
    overview.daily = [(day, *buckets[day]) for day in days]
    earlier = overview.daily[:7]
    overview.previous_total = sum(row[1] for row in earlier)
    overview.previous_urgent = sum(row[2] for row in earlier)
    overview.previous_specific = sum(row[3] for row in earlier)


def build(db: Session, user: User) -> Overview:
    """Everything the overview page shows, in one pass over this user's matches."""
    since = dt.datetime.now(dt.UTC) - WINDOW
    dependencies = dependencies_for(user.profile)
    overview = Overview(
        dependencies=dependencies,
        currency=(user.profile.currency if user.profile else None) or DEFAULT_CURRENCY,
    )

    rows = db.execute(
        select(Match, Article, ImpactEstimate)
        .join(Article, Article.id == Match.article_id)
        .outerjoin(
            ImpactEstimate,
            (ImpactEstimate.article_id == Match.article_id)
            & (ImpactEstimate.user_id == Match.user_id),
        )
        .where(Match.user_id == user.id, Match.matched_at >= since)
        .order_by(Article.published_at.desc().nullslast())
        .limit(200)
    ).all()

    items = [Item(article=article, match=match, estimate=estimate)
             for match, article, estimate in rows]
    for item in items:
        item.score = _score(item, dependencies)

    overview.total_items = len(items)
    overview.urgent_count = sum(1 for item in items if item.urgent)
    overview.specific_count = sum(1 for item in items if item.specific)
    _fill_daily(db, user, overview)

    priced = [item for item in items if item.money is not None]

    distinct = distinct_changes(priced)
    overview.priced_count = len(distinct)
    for item in distinct:
        estimate = item.estimate
        low, high = float(estimate.impact_low_amount), float(estimate.impact_high_amount)
        # Exposure is the cost side only. Netting a diesel saving against a
        # cement rise would hide both, and they are not the same decision.
        if low + high > 0:
            overview.exposure_low += min(abs(low), abs(high))
            overview.exposure_high += max(abs(low), abs(high))
        # The percentage over the same distinct set, in the same pass. It
        # used to be summed in the serialiser over the six ranked cards,
        # so one OGRA revision reported by two outlets counted twice in
        # the percentage and once in the amount, and a priced change
        # ranked seventh was in one and not the other.
        pct_low = float(estimate.impact_low_pct or 0)
        pct_high = float(estimate.impact_high_pct or 0)
        if pct_low + pct_high > 0:
            overview.exposure_pct_low += min(abs(pct_low), abs(pct_high))
            overview.exposure_pct_high += max(abs(pct_low), abs(pct_high))

    ranked = sorted(items, key=lambda item: -item.score)
    overview.risks = [item for item in ranked if not item.is_opportunity][:6]
    overview.opportunities = [item for item in ranked if item.is_opportunity][:3]

    # "Everything else" has to mean everything else. Repeating the six cards
    # directly above makes a page look padded, which is the impression a
    # dashboard can least afford -- a reader who notices the same story twice
    # stops trusting the count beside it.
    shown = {item.article.id for item in overview.risks + overview.opportunities}
    overview.recent = [item for item in items if item.article.id not in shown][:8]

    overview.can_price = can_price(user.profile)
    overview.indicators = indicators_for(db, dependencies)
    overview.competitor_moves = competitor_moves(db, user, since)
    overview.tracked_companies = len(overview.competitor_moves)
    # One query for every story on the page, then the reading goes on the
    # items that have one. Done here rather than in the serialiser, which
    # is deliberately given assembled data and no session.
    from app.analysis import implications

    shown = [
        item
        for group in (overview.risks, overview.opportunities, overview.recent)
        for item in group
    ]
    by_story = implications.for_stories(
        db, user, [item.article.story_id for item in shown if item.article.story_id]
    )
    for item in shown:
        item.implication = by_story.get(item.article.story_id)

    return overview

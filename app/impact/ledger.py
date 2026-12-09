"""Every priced change in one place, and the working behind each figure.

The estimator has been computing these since Phase 4 and showing them one at
a time, riding along on a feed item. This assembles them into the view §7
asks for: what the last quarter actually did to this business's costs, which
changes drove it, and -- for any single figure -- the facts, dials and
profile that produced it.

**One entry per change, never per article.** Three outlets covering the same
OGRA revision produce three estimates of the same rupees, and adding them up
would tell a reader their diesel bill moved three times as far as it did.
`app/users/overview.py` already solved this and `distinct_changes` is reused
here rather than reimplemented: one deduplication rule, in one place, so the
dashboard total and the impact page can never disagree.

**Costs and savings are not netted.** A diesel saving set against a cement
rise hides both, and they are not the same decision -- one is a windfall to
bank and the other is a bill to plan for. They are totalled separately and
shown separately, which is the same call the overview's exposure tile makes.

**There is no expected case, and that is deliberate.** §7 asks for best,
expected and worst. The estimator produces a band from coefficient ranges,
so the two ends are honest: for a cost, the low end is the better outcome
and the high end the worse one. An "expected" figure in the middle would be
a midpoint of a range that carries no distribution -- a number nothing
computed, presented with more authority than either end it came from. The
width *is* the uncertainty, and `app/api/v1/schemas.py` has refused to
collapse it since the first estimate shipped. The page says which end is
which instead of inventing a third.

**What could not be priced is part of the answer.** An article matched and
not estimated is not a gap in the page; it is the estimator saying so, with
a reason a reader can usually act on -- most often a profile question
nobody has answered yet.
"""

from __future__ import annotations

import datetime as dt
from collections import Counter
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.impact.profile import can_price
from app.countries import DEFAULT_CURRENCY
from app.models.content import Article
from app.models.impact import ImpactEstimate
from app.models.matching import Match
from app.models.user import User
from app.users.overview import Item, distinct_changes

#: How far back the page looks. A quarter is long enough for a monthly line
#: to have a shape and short enough that the total still describes the
#: business as it is now.
WINDOW = dt.timedelta(days=90)

#: Rows read before deduplication. The same ceiling the overview uses, for
#: the same reason: a reader who matched four hundred articles in a quarter
#: is not served better by a slower page.
MAX_ROWS = 400


@dataclass
class Change:
    """One priced change, with the article it was read from."""

    estimate: ImpactEstimate
    article: Article

    @property
    def low(self) -> float:
        return float(self.estimate.impact_low_amount or 0)

    @property
    def high(self) -> float:
        return float(self.estimate.impact_high_amount or 0)

    @property
    def is_saving(self) -> bool:
        """Negative means money not spent. See the module docstring."""
        return self.low + self.high < 0

    @property
    def smaller(self) -> float:
        """The nearer end of the band, sign dropped."""
        return min(abs(self.low), abs(self.high))

    @property
    def larger(self) -> float:
        return max(abs(self.low), abs(self.high))

    @property
    def month(self) -> str | None:
        """The month this change belongs to, as YYYY-MM.

        The article's publication date, falling back to when we fetched it.
        A change is dated to when it was reported rather than when we got
        round to pricing it, so a backfill does not pile a quarter of
        history into this month.
        """
        when = self.article.published_at or self.article.fetched_at
        return when.strftime("%Y-%m") if when else None


@dataclass
class Unpriced:
    """One matched article the estimator declined to price, and why."""

    article: Article
    reason: str


@dataclass
class Month:
    """One month of cost exposure, for the line."""

    month: str
    low: float = 0.0
    high: float = 0.0
    changes: int = 0


@dataclass
class Ledger:
    """Everything the impact page shows."""

    currency: str = DEFAULT_CURRENCY
    costs: list[Change] = field(default_factory=list)
    savings: list[Change] = field(default_factory=list)
    unpriced: list[Unpriced] = field(default_factory=list)
    months: list[Month] = field(default_factory=list)
    #: How many matched articles were looked at, priced or not. The
    #: denominator for "we could price 12 of 40", which is the honest way to
    #: present coverage.
    considered: int = 0
    #: False when the profile is missing what every formula needs. Drives the
    #: one nudge on the page, because "nothing priced" without a way to fix
    #: it is a dead end rather than an empty state.
    can_price: bool = True

    @property
    def cost_low(self) -> float:
        return sum(change.smaller for change in self.costs)

    @property
    def cost_high(self) -> float:
        return sum(change.larger for change in self.costs)

    @property
    def saving_low(self) -> float:
        return sum(change.smaller for change in self.savings)

    @property
    def saving_high(self) -> float:
        return sum(change.larger for change in self.savings)

    @property
    def priced_count(self) -> int:
        return len(self.costs) + len(self.savings)


def _reasons(unpriced: list[Unpriced], limit: int = 4) -> list[tuple[str, int]]:
    """The commonest reasons nothing could be priced, most frequent first.

    Forty articles with the same missing profile field is one thing to fix,
    not forty. Grouping is what turns a list of refusals into a task.
    """
    counted = Counter(item.reason for item in unpriced if item.reason)
    return counted.most_common(limit)


def build(db: Session, user: User, window: dt.timedelta = WINDOW) -> Ledger:
    """Assemble the impact page for one user.

    One query, then arithmetic. Everything shown is already stored: this
    computes no estimate and calls no model, which is what makes it safe on
    a page load.
    """
    since = dt.datetime.now(dt.UTC) - window
    profile = user.profile

    ledger = Ledger(
        currency=(profile.currency if profile else None) or DEFAULT_CURRENCY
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
        .limit(MAX_ROWS)
    ).all()

    ledger.considered = len(rows)

    # `Item` is what `distinct_changes` reads, and reusing it is the point:
    # the deduplication rule lives in one module and both pages obey it.
    items = [
        Item(article=article, match=match, estimate=estimate)
        for match, article, estimate in rows
    ]

    priced = [item for item in items if item.money is not None]
    for item in distinct_changes(priced):
        change = Change(estimate=item.estimate, article=item.article)
        (ledger.savings if change.is_saving else ledger.costs).append(change)

    for item in items:
        estimate = item.estimate
        if estimate is not None and not estimate.estimated:
            ledger.unpriced.append(
                Unpriced(article=item.article, reason=estimate.unestimable_reason or "")
            )

    ledger.months = _months(ledger.costs, since)
    ledger.can_price = can_price(profile)
    return ledger


def _months(costs: list[Change], since: dt.datetime) -> list[Month]:
    """Cost exposure by month, oldest first, with empty months kept.

    Dropping a month with no priced change would close the gap and draw a
    line that implies costs moved steadily from one point to the next. An
    empty month is a real reading -- nothing we could price happened -- and
    the line should show the flat stretch.

    Only the cost side. A savings line on the same axis would have to be
    read against a different sign, and two series that mean opposite things
    sharing an axis is how a chart gets misread.
    """
    buckets: dict[str, Month] = {}

    # Seed every month in the window so the gaps survive.
    cursor = dt.datetime(since.year, since.month, 1, tzinfo=dt.UTC)
    end = dt.datetime.now(dt.UTC)
    while cursor <= end:
        key = cursor.strftime("%Y-%m")
        buckets[key] = Month(month=key)
        cursor = (
            dt.datetime(cursor.year + 1, 1, 1, tzinfo=dt.UTC)
            if cursor.month == 12
            else dt.datetime(cursor.year, cursor.month + 1, 1, tzinfo=dt.UTC)
        )

    for change in costs:
        key = change.month
        # A change dated before the window can arrive through a match made
        # inside it -- an old article matched today. It is counted in the
        # totals, where it belongs, but it has no column to stand in.
        if key is None or key not in buckets:
            continue
        bucket = buckets[key]
        bucket.low += change.smaller
        bucket.high += change.larger
        bucket.changes += 1

    return [buckets[key] for key in sorted(buckets)]


def working(db: Session, user: User, article_id: int) -> ImpactEstimate | None:
    """One estimate's stored audit trail, or None if there is not one.

    Scoped to this user, deliberately. An estimate is computed against one
    business's profile and is meaningless -- and nobody else's business --
    for another.
    """
    return db.scalars(
        select(ImpactEstimate).where(
            ImpactEstimate.user_id == user.id,
            ImpactEstimate.article_id == article_id,
        )
    ).first()

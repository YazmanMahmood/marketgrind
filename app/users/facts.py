"""The figures our sources printed, as a ledger anyone signed in can read.

Every row in `extracted_facts` is a number that appeared in an article and
was checked against its text before it was stored. This module lists them,
newest first, and sums them up per commodity: how many readings, the latest
one, and how far it has moved since the first reading in the window.

Not per reader. The feed and the overview answer "what reached *me*"; this
answers "what did the press print a figure for", which is the same for
everyone and is the raw material the per-reader answers are built from. A
reader who wants only what they buy has the dependencies page for that.

What is deliberately not here: any figure that was not printed. A commodity
with one reading has no change; a commodity with none is not listed. The
summary is arithmetic over stored rows, never a model's view of the market.
"""

from __future__ import annotations

import datetime as dt
from collections import Counter
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models.content import Article, ExtractedFact

#: The windows the page may ask for. Served, so the control cannot offer a
#: range the server would refuse.
WINDOW_CHOICES = (30, 90, 180, 365)
DEFAULT_WINDOW = 90


@dataclass
class Reading:
    """One printed figure, at the moment it was printed."""

    date: dt.date
    value: float
    unit: str | None
    article_id: int
    source_name: str


@dataclass
class Summary:
    """One commodity across the window."""

    commodity: str
    count: int
    unit: str | None
    readings: list[Reading] = field(default_factory=list)

    @property
    def latest(self) -> Reading | None:
        return self.readings[-1] if self.readings else None

    @property
    def first(self) -> Reading | None:
        return self.readings[0] if self.readings else None

    @property
    def change(self) -> float | None:
        """Fraction moved from the first reading to the latest, or None.

        None with fewer than two readings, or when the first is zero: one
        figure is not a trend, and a change off a zero base is not a figure.
        """
        if len(self.readings) < 2 or not self.first or not self.first.value:
            return None
        return (self.latest.value - self.first.value) / abs(self.first.value)


def window_for(days: int | None) -> int:
    """Clamp a requested window to one we offer."""
    return days if days in WINDOW_CHOICES else DEFAULT_WINDOW


def _since(days: int) -> dt.datetime:
    return dt.datetime.now(dt.UTC) - dt.timedelta(days=days)


def _when(fact: ExtractedFact, article: Article) -> dt.date | None:
    """The day a figure applies to: its own effective date, else the day it
    was printed. A fact with neither is not plotted."""
    if fact.effective_date:
        return fact.effective_date
    return article.published_at.date() if article.published_at else None


def _market_conditions(markets: tuple[str, ...] | None) -> list:
    """Keep the ledger to these markets' sources. None is every market."""
    from app.models.source import Source

    if not markets:
        return []
    return [Article.source_id.in_(select(Source.id).where(Source.country.in_(list(markets))))]


def browse(
    db: Session,
    commodity: str | None = None,
    days: int = DEFAULT_WINDOW,
    offset: int = 0,
    limit: int = 50,
    markets: tuple[str, ...] | None = None,
) -> tuple[list[tuple[ExtractedFact, Article]], int]:
    """Facts newest first, optionally for one commodity and for the
    reader's markets only. Returns (rows, total)."""
    conditions = [Article.published_at >= _since(days), *_market_conditions(markets)]
    if commodity:
        conditions.append(ExtractedFact.commodity == commodity)

    total = db.scalar(
        select(func.count(ExtractedFact.id))
        .join(Article, Article.id == ExtractedFact.article_id)
        .where(*conditions)
    ) or 0

    rows = db.execute(
        select(ExtractedFact, Article)
        .join(Article, Article.id == ExtractedFact.article_id)
        .options(joinedload(Article.source))
        .where(*conditions)
        .order_by(Article.published_at.desc().nullslast(), ExtractedFact.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return [(fact, article) for fact, article in rows], total


def summaries(
    db: Session, days: int = DEFAULT_WINDOW, markets: tuple[str, ...] | None = None
) -> list[Summary]:
    """Every commodity with at least one reading in the window.

    Ordered by how many readings it has, so the things the press writes
    about most sit first. Readings inside a summary are oldest first, which
    is what a chart and a first-to-latest change both want. A reader's
    markets keep a Saudi price out of a Lahore chart.
    """
    rows = db.execute(
        select(ExtractedFact, Article)
        .join(Article, Article.id == ExtractedFact.article_id)
        .options(joinedload(Article.source))
        .where(
            Article.published_at >= _since(days),
            ExtractedFact.commodity.is_not(None),
            *_market_conditions(markets),
        )
        .order_by(Article.published_at.asc())
    ).all()

    by_commodity: dict[str, Summary] = {}
    for fact, article in rows:
        summary = by_commodity.setdefault(
            fact.commodity, Summary(commodity=fact.commodity, count=0, unit=fact.unit)
        )
        summary.count += 1
        summary.unit = summary.unit or fact.unit
        when = _when(fact, article)
        value = fact.new_value if fact.new_value is not None else fact.magnitude
        if when is None or value is None:
            continue
        summary.readings.append(
            Reading(
                date=when,
                value=float(value),
                unit=fact.unit,
                article_id=article.id,
                source_name=article.source.name if article.source else "",
            )
        )

    for summary in by_commodity.values():
        summary.readings.sort(key=lambda reading: reading.date)
        settle_unit(summary)

    return sorted(by_commodity.values(), key=lambda item: (-item.count, item.commodity))


def settle_unit(summary: Summary) -> None:
    """Keep one unit per commodity, so first-to-latest is a move and not a
    change of subject.

    The extractor files whatever the press printed, and the press prints
    wheat as dollars a bushel one day and as a percentage change the next.
    Compared across units the page said wheat was up 867%, electricity was
    2.86 "cents per kilowatt hour" (the rupees-per-unit surcharge wearing
    another reading's unit), and remittances had fallen 80% (billions
    against a percentage). The unit with the most readings wins; on a tie,
    the one printed most recently. Readings in any other unit are dropped
    from the series and the count, because a figure that cannot be put on
    the same axis is not a reading of this price. They are still on the
    page, in the full list underneath, with their own unit beside them.
    """
    units = Counter(reading.unit for reading in summary.readings)
    if len(units) <= 1:
        summary.unit = next(iter(units), summary.unit)
        summary.count = len(summary.readings) or summary.count
        return
    most = max(units.values())
    chosen = next(
        reading.unit for reading in reversed(summary.readings) if units[reading.unit] == most
    )
    summary.unit = chosen
    summary.readings = [reading for reading in summary.readings if reading.unit == chosen]
    summary.count = len(summary.readings)

"""The impact page's arithmetic, and the three ways it could lie.

Every figure on this page is a sum, which is exactly what makes it dangerous.
A page that overstates a business's exposure by a factor of three is worse
than one that shows nothing, because somebody budgets against it.

So: one entry per real change and not per article reporting it, costs and
savings never netted against each other, and no invented midpoint between the
two ends of a band that carries no distribution.

The deduplication rule itself is tested in `tests/test_users.py`, where it
lives. This module reuses it rather than reimplementing it, which is the
point -- two pages adding up the same estimates differently is how a product
loses an argument with its own dashboard.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest

from app.impact import ledger
from app.models.content import Article
from app.models.enums import (
    AnalysisStatus,
    Confidence,
    Language,
    Topic,
    TranslationStatus,
    Urgency,
)
from app.models.impact import ImpactEstimate

NOW = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)


def article(article_id: int, when: dt.datetime = NOW, story_id: int | None = None):
    return Article(
        id=article_id,
        source_id=1,
        url=f"https://x.invalid/{article_id}",
        url_canonical="c",
        url_hash=f"h{article_id}",
        title="Diesel up Rs 8",
        title_key="k",
        published_at=when,
        fetched_at=when,
        story_id=story_id,
        original_language=Language.ENGLISH,
        translation_status=TranslationStatus.NOT_NEEDED,
        analysis_status=AnalysisStatus.DONE,
        analysis_attempts=1,
        topic=Topic.FUEL,
        urgency=Urgency.HIGH,
    )


def estimate(article_id: int, low: str, high: str):
    return ImpactEstimate(
        user_id=7,
        article_id=article_id,
        topic=Topic.FUEL,
        estimated=True,
        impact_low_amount=Decimal(low),
        impact_high_amount=Decimal(high),
        currency="PKR",
        confidence=Confidence.MEDIUM,
    )


def change(article_id: int, low: str, high: str, when: dt.datetime = NOW):
    return ledger.Change(
        estimate=estimate(article_id, low, high),
        article=article(article_id, when),
    )


# -- the band ----------------------------------------------------------------


def test_a_cost_band_reads_smallest_first() -> None:
    cost = change(1, "6200", "9600")
    assert not cost.is_saving
    assert (cost.smaller, cost.larger) == (6200, 9600)


def test_a_saving_is_a_negative_band_and_still_reads_smallest_first() -> None:
    """The bug this ordering exists to prevent.

    A saving is stored negative, so printing its ends in stored order gives
    "Rs 3,800 to Rs 2,400" -- which looks like a mistake and undermines the
    figure beside it. Dropping the sign reverses the ends, so the direction
    has to travel separately rather than be inferred back out of a number
    the client has already been handed in absolute form.
    """
    saving = change(1, "-3800", "-2400")
    assert saving.is_saving
    assert (saving.smaller, saving.larger) == (2400, 3800)


def test_the_two_ends_are_never_collapsed_to_a_midpoint() -> None:
    """§7 asks for best, expected and worst. There is no expected.

    The band comes from coefficient ranges and carries no distribution, so a
    midpoint would be a figure nothing computed, printed with more authority
    than either end it came from. The ledger exposes the two ends and the
    page labels which is the better outcome.
    """
    names = set(ledger.Ledger.__dataclass_fields__) | {
        name for name in dir(ledger.Ledger) if not name.startswith("_")
    }
    for banned in ("expected", "midpoint", "average", "mean"):
        assert not any(banned in name for name in names), (
            f"a field named for {banned!r} would invent a figure nothing computed"
        )


# -- the totals --------------------------------------------------------------


def test_costs_and_savings_are_totalled_separately() -> None:
    """Netting them hides both.

    A diesel saving set against a cement rise is not one smaller number: one
    is a windfall to bank and the other a bill to plan for, and they are not
    the same decision.
    """
    book = ledger.Ledger(
        costs=[change(1, "6200", "9600"), change(2, "1000", "2000")],
        savings=[change(3, "-3800", "-2400")],
    )

    assert (book.cost_low, book.cost_high) == (7200, 11600)
    assert (book.saving_low, book.saving_high) == (2400, 3800)
    assert book.priced_count == 3


def test_an_empty_ledger_totals_zero_rather_than_failing() -> None:
    book = ledger.Ledger()
    assert (book.cost_low, book.cost_high, book.priced_count) == (0, 0, 0)


# -- the monthly line --------------------------------------------------------


def test_a_month_with_nothing_priced_keeps_its_place() -> None:
    """Dropping it would close the gap and draw a line implying costs moved
    steadily from one point to the next. "Nothing we could price happened"
    is a real reading, and the line should show the flat stretch."""
    since = dt.datetime(2026, 9, 15, tzinfo=dt.UTC)
    months = ledger._months(
        [change(1, "6200", "9600", when=dt.datetime(2026, 11, 3, tzinfo=dt.UTC))],
        since,
    )

    by_month = {month.month: month for month in months}
    assert "2026-09" in by_month and "2026-10" in by_month
    assert by_month["2026-10"].changes == 0
    assert by_month["2026-10"].high == 0
    assert by_month["2026-11"].changes == 1
    assert by_month["2026-11"].high == 9600


def test_the_months_come_back_oldest_first() -> None:
    """A line drawn right to left is a line read backwards."""
    months = ledger._months([], dt.datetime(2026, 9, 15, tzinfo=dt.UTC))
    assert [month.month for month in months] == sorted(
        month.month for month in months
    )


def test_a_change_older_than_the_window_does_not_invent_a_column() -> None:
    """An old article can be matched today, which puts it in the totals with
    no column to stand in. Silently adding a month outside the window would
    stretch the axis to a point the rest of the page does not cover."""
    since = dt.datetime(2026, 11, 1, tzinfo=dt.UTC)
    months = ledger._months(
        [change(1, "6200", "9600", when=dt.datetime(2025, 4, 2, tzinfo=dt.UTC))],
        since,
    )

    assert all(month.month >= "2026-11" for month in months)
    assert sum(month.changes for month in months) == 0


def test_a_month_sums_every_change_that_falls_in_it() -> None:
    since = dt.datetime(2026, 11, 1, tzinfo=dt.UTC)
    november = dt.datetime(2026, 11, 20, tzinfo=dt.UTC)
    months = ledger._months(
        [change(1, "6200", "9600", november), change(2, "1000", "2000", november)],
        since,
    )

    by_month = {month.month: month for month in months}
    assert by_month["2026-11"].changes == 2
    assert (by_month["2026-11"].low, by_month["2026-11"].high) == (7200, 11600)


def test_a_change_dates_to_when_it_was_reported_not_when_it_was_priced() -> None:
    """Otherwise a backfill piles a quarter of history into this month."""
    old = change(1, "6200", "9600", when=dt.datetime(2026, 10, 9, tzinfo=dt.UTC))
    assert old.month == "2026-10"


def test_the_line_crosses_a_year_boundary_without_losing_a_month() -> None:
    """December to January is the one place a month-stepping loop goes wrong,
    and it does so silently -- by looping forever or by skipping a column."""
    months = ledger._months([], dt.datetime(2025, 11, 1, tzinfo=dt.UTC))
    keys = [month.month for month in months]

    assert "2025-12" in keys and "2026-01" in keys
    assert keys == sorted(set(keys)), "a month was repeated or came back unsorted"


# -- what could not be priced ------------------------------------------------


def test_the_reasons_nothing_could_be_priced_are_grouped() -> None:
    """Forty articles blocked by one unanswered profile question is one thing
    to fix, not forty. A list would bury that; a count states it."""
    missing = "We need a rough monthly revenue before we can put this in rupees."
    no_figure = "The article gives no figure to work from."

    reasons = ledger._reasons(
        [ledger.Unpriced(article=article(i), reason=missing) for i in range(1, 6)]
        + [ledger.Unpriced(article=article(9), reason=no_figure)]
    )

    assert reasons[0] == (missing, 5)
    assert (no_figure, 1) in reasons


def test_an_empty_reason_is_not_offered_as_one() -> None:
    """A blank line under "why we could not price these" is worse than no
    line: it reads as a bug rather than as an absence."""
    reasons = ledger._reasons([ledger.Unpriced(article=article(1), reason="")])
    assert reasons == []


@pytest.mark.parametrize("count", [1, 3, 10])
def test_only_the_commonest_reasons_are_returned(count: int) -> None:
    reasons = ledger._reasons(
        [
            ledger.Unpriced(article=article(i), reason=f"reason {i}")
            for i in range(count)
        ]
    )
    assert len(reasons) == min(count, 4)

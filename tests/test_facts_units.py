"""One unit per commodity on the facts page.

The extractor files whatever the press printed, and the press prints the
same commodity in different units on different days. A first-to-latest
change computed across units is not a move; it is a change of subject. The
rule is pure arithmetic over readings, so it is tested without a database.
"""

from __future__ import annotations

import datetime as dt

from app.users.facts import Reading, Summary, settle_unit


def reading(day: int, value: float, unit: str | None) -> Reading:
    return Reading(
        date=dt.date(2026, 12, day),
        value=value,
        unit=unit,
        article_id=day,
        source_name="Dawn",
    )


def test_the_commonest_unit_wins_and_the_rest_are_dropped() -> None:
    summary = Summary(commodity="wheat", count=4, unit="percent")
    summary.readings = [
        reading(1, 0.6, "percent"),
        reading(2, 5.74, "USD per bushel"),
        reading(3, 5.8, "USD per bushel"),
        reading(4, 5.8, "USD per bushel"),
    ]

    settle_unit(summary)

    assert summary.unit == "USD per bushel"
    assert [r.value for r in summary.readings] == [5.74, 5.8, 5.8]
    assert summary.count == 3
    # 5.74 -> 5.8, not 0.6 -> 5.8 (which read as +867%).
    assert round(summary.change or 0, 3) == round((5.8 - 5.74) / 5.74, 3)


def test_a_tie_goes_to_the_unit_printed_most_recently() -> None:
    summary = Summary(commodity="electricity", count=2, unit="cents per kilowatt hour")
    summary.readings = [
        reading(1, 11.7, "cents per kilowatt hour"),
        reading(2, 2.86, "PKR per unit"),
    ]

    settle_unit(summary)

    assert summary.unit == "PKR per unit"
    assert [r.value for r in summary.readings] == [2.86]
    assert summary.change is None, "one reading is not a move"


def test_a_single_unit_is_left_alone() -> None:
    summary = Summary(commodity="diesel", count=2, unit=None)
    summary.readings = [reading(1, 341, "PKR per litre"), reading(2, 337, "PKR per litre")]

    settle_unit(summary)

    assert summary.unit == "PKR per litre"
    assert summary.count == 2
    assert summary.change is not None and summary.change < 0


def test_no_readings_keeps_the_count_of_facts() -> None:
    summary = Summary(commodity="cement", count=3, unit="PKR per bag")

    settle_unit(summary)

    assert summary.count == 3
    assert summary.unit == "PKR per bag"

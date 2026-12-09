"""The market brief, held to its evidence. No model, no database."""

from __future__ import annotations

import datetime as dt

from app.users import market_analysis as ma

ITEMS = [
    ma.Item(index=1, article_id=10, title="Petrol up Rs2", source_name="BR",
            published_at=dt.datetime(2026, 12, 5, tzinfo=dt.UTC), topic="fuel", urgency="high",
            summary="Petrol rose to Rs313.", why="you follow fuel",
            figures=["petrol 311 -> 313 PKR per litre"], band="0.02% – 0.04% of monthly cost"),
    ma.Item(index=2, article_id=11, title="Cement up Rs30", source_name="Dawn",
            published_at=dt.datetime(2026, 12, 4, tzinfo=dt.UTC), topic="commodity_prices",
            urgency="high", summary=None, why="you buy cement"),
]


def test_cited_claims_survive_in_every_section() -> None:
    themes, effects, watch, overall, gaps = ma.parse(
        {
            "themes": [{"title": "Fuel", "text": "Petrol rose.", "refs": [1]}],
            "effects": [{"text": "Delivery costs edge up.", "refs": [1]}],
            "watch": [{"text": "Cement pricing.", "refs": ["2"]}],
            "overall": "Costs rose.",
            "gaps": ["Diesel is not covered."],
        },
        ITEMS,
    )
    assert [t.title for t in themes] == ["Fuel"] and themes[0].refs == [1]
    assert effects[0].refs == [1] and watch[0].refs == [2]
    assert overall == "Costs rose." and gaps == ["Diesel is not covered."]


def test_an_uncited_effect_is_a_gap() -> None:
    _, effects, _, _, gaps = ma.parse(
        {"effects": [{"text": "Your margins will halve.", "refs": []}]}, ITEMS
    )
    assert effects == []
    assert any("Your margins will halve" in gap for gap in gaps)


def test_a_citation_we_did_not_hand_over_is_ignored() -> None:
    themes, _, _, _, gaps = ma.parse(
        {"themes": [{"title": "Rates", "text": "x", "refs": [9, True, 1.5]}]}, ITEMS
    )
    assert themes == [] and len(gaps) == 1


def test_garbage_in_is_empty_not_an_exception() -> None:
    assert ma.parse(None, ITEMS) == ([], [], [], "", [])
    assert ma.parse({"themes": "no", "effects": 3, "watch": None, "gaps": "x"}, ITEMS) == (
        [], [], [], "", [],
    )


def test_the_instructions_forbid_forecasts_and_invented_figures() -> None:
    for phrase in ("do not forecast", "Never invent a figure", "NOTHING else"):
        assert phrase in ma.INSTRUCTIONS


def test_a_band_is_written_the_way_the_pages_write_it() -> None:
    assert ma._pct(0.0123) == "1.2%"
    assert ma._pct(0.123) == "12%"
    assert ma._pct(0.0002) == "0.02%"

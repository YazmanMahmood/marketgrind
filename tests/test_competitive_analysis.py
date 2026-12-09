"""The competitive brief, held to its evidence.

`parse` is the whole guarantee: whatever the model writes, a move with no
valid citation is a gap, a pressure rating with no move behind it is
nothing, and a citation of a number we never handed over is not a
citation. These run with no model and no database.
"""

from __future__ import annotations

import datetime as dt

from app.competitors import analysis

ROWS = [
    analysis.Row(company_id=1, name="Lucky Cement", relationship="competitor", scale="major"),
    analysis.Row(company_id=2, name="Maple Leaf Cement", relationship="competitor", scale="peer"),
]
ITEMS = [
    analysis.Item(
        index=1, company_id=1, company="Lucky Cement", source="article", kind="expansion",
        headline="Commissioned a second line at Pezu", evidence="a second line at Pezu",
        occurred_on=dt.date(2026, 12, 1), url="/feed/88", verification="reported",
    ),
    analysis.Item(
        index=2, company_id=1, company="Lucky Cement", source="post", kind="campaign",
        headline="Winter discount on bulk orders", evidence="20% off bulk",
        occurred_on=dt.date(2026, 12, 3), url="https://x/p/1", verification="assessed",
    ),
]


def test_a_cited_move_survives_with_its_references() -> None:
    briefs, overall, gaps = analysis.parse(
        {
            "companies": [
                {"name": "Lucky Cement", "summary": "Busy.", "moves": [
                    {"text": "Added capacity at Pezu", "refs": [1]},
                ], "pressure": "high", "why": "Capacity nearby [1]."},
            ],
            "overall": "One company moved.",
            "gaps": ["Pricing is not known."],
        },
        ROWS, ITEMS,
    )
    assert overall == "One company moved."
    assert gaps == ["Pricing is not known."]
    brief = briefs[0]
    assert brief.company_id == 1
    assert [m.refs for m in brief.moves] == [[1]]
    assert brief.pressure == "high" and brief.why


def test_an_uncited_move_becomes_a_gap_and_takes_the_pressure_with_it() -> None:
    briefs, _, gaps = analysis.parse(
        {"companies": [{"name": "Maple Leaf Cement", "summary": "Expanding fast.",
                        "moves": [{"text": "Opened a plant in Lahore", "refs": []}],
                        "pressure": "high", "why": "A plant."}]},
        ROWS, ITEMS,
    )
    brief = briefs[0]
    assert brief.moves == []
    assert brief.pressure is None and brief.why == ""
    assert any("Opened a plant in Lahore" in gap for gap in gaps)


def test_a_citation_of_a_number_we_never_handed_over_does_not_count() -> None:
    briefs, _, gaps = analysis.parse(
        {"companies": [{"name": "Lucky Cement", "summary": "x",
                        "moves": [{"text": "Bought a rival", "refs": [99, "7", True, 1.5]}]}]},
        ROWS, ITEMS,
    )
    assert briefs[0].moves == []
    assert len(gaps) == 1


def test_a_string_number_is_read_but_a_float_is_not() -> None:
    briefs, _, _ = analysis.parse(
        {"companies": [{"name": "Lucky Cement", "summary": "x",
                        "moves": [{"text": "Capacity", "refs": ["2", 1.0]}]}]},
        ROWS, ITEMS,
    )
    assert briefs[0].moves[0].refs == [2]


def test_an_unknown_pressure_word_is_dropped() -> None:
    briefs, _, _ = analysis.parse(
        {"companies": [{"name": "Lucky Cement", "summary": "x",
                        "moves": [{"text": "Capacity", "refs": [1]}], "pressure": "extreme"}]},
        ROWS, ITEMS,
    )
    assert briefs[0].pressure is None


def test_garbage_in_is_an_empty_brief_not_an_exception() -> None:
    assert analysis.parse(None, ROWS, ITEMS) == ([], "", [])
    assert analysis.parse({"companies": "nope", "gaps": 3}, ROWS, ITEMS) == ([], "", [])


def test_the_instructions_forbid_the_usual_inventions() -> None:
    for phrase in ("Do not estimate size, revenue, market share", "must cite the numbers", "NOTHING else"):
        assert phrase in analysis.INSTRUCTIONS

"""Tests for the rule that the model may not invent numbers.

This is the architectural constraint from the brief, and these tests are what
make it a constraint rather than a hope. A prompt can ask a model not to
calculate. Only code can stop it.

The article text used throughout is a plausible Pakistani fuel-price report,
because that is the case where the temptation is strongest: the article gives
two prices, and the difference between them is a number the model can work out
in its head and report as though it had read it.
"""

from __future__ import annotations

from decimal import Decimal

from app.analysis.schema import FactOut
from app.analysis.verify import (
    evidence_supported,
    numbers_in,
    verify_fact,
    verify_facts,
)

TITLE = "Govt raises petrol price by Rs2 for first fortnight of December"

ARTICLE = (
    "The federal government has increased the price of petrol by Rs2 per litre "
    "to Rs253.50, with effect from midnight on 5 December. The price of high "
    "speed diesel was reduced by Re1 to Rs256.75 for the same period. "
    "The decision follows a recommendation from the Oil and Gas Regulatory "
    "Authority, which cited movement in international markets."
)


def _facts(fact: FactOut):
    return verify_facts([fact], title=TITLE, body=ARTICLE)


# -- the mechanics -----------------------------------------------------------


def test_numbers_are_read_out_of_the_text() -> None:
    found = numbers_in(ARTICLE)
    assert Decimal("2") in found
    assert Decimal("253.50") in found
    assert Decimal("256.75") in found
    assert Decimal("1") in found


def test_formatting_does_not_change_a_number() -> None:
    """Rs253.50 in the article and 253.5 from the model are the same figure,
    and a check that said otherwise would reject correct work all day."""
    assert Decimal("253.5") in numbers_in("The new price is Rs253.50 per litre.")
    assert Decimal("1234") in numbers_in("Revenue reached 1,234 million rupees.")


def test_a_sentence_from_the_article_is_recognised() -> None:
    assert evidence_supported(
        "The federal government has increased the price of petrol by Rs2 per litre "
        "to Rs253.50.",
        ARTICLE,
    )


def test_a_sentence_that_is_not_in_the_article_is_not() -> None:
    assert not evidence_supported(
        "Cement manufacturers announced a Rs30 increase in the price of a bag.",
        ARTICLE,
    )


# -- what gets kept ----------------------------------------------------------


def test_a_figure_stated_in_the_article_is_kept() -> None:
    report = _facts(
        FactOut(
            commodity="petrol",
            direction="up",
            magnitude=Decimal("2"),
            unit="PKR_per_litre",
            new_value=Decimal("253.50"),
            evidence="The federal government has increased the price of petrol by "
            "Rs2 per litre to Rs253.50, with effect from midnight on 5 December.",
        )
    )
    assert len(report.facts) == 1
    assert report.facts[0].magnitude == Decimal("2")
    assert report.facts[0].new_value == Decimal("253.50")
    assert not report.anything_dropped


def test_a_direction_with_no_figure_is_kept() -> None:
    """"Diesel prices fell" is real information. The product can say exactly
    that, and Phase 8 will report that it cannot put a number on it."""
    report = _facts(
        FactOut(
            commodity="diesel",
            direction="down",
            evidence="The price of high speed diesel was reduced by Re1 to Rs256.75 "
            "for the same period.",
        )
    )
    assert len(report.facts) == 1
    assert report.facts[0].direction is not None
    assert report.facts[0].magnitude is None


# -- what gets thrown away ---------------------------------------------------


def test_an_invented_figure_is_dropped() -> None:
    """The article never mentions 9.5. A number that is not in the article did
    not come from the article."""
    report = _facts(
        FactOut(
            commodity="petrol",
            direction="up",
            magnitude=Decimal("9.5"),
            unit="PKR_per_litre",
            evidence="The federal government has increased the price of petrol by "
            "Rs2 per litre to Rs253.50, with effect from midnight on 5 December.",
        )
    )
    assert report.facts == [] or report.facts[0].magnitude is None
    assert report.dropped_fields


def test_a_calculated_figure_is_dropped_but_its_inputs_survive() -> None:
    """The important case.

    The article gives 253.50 and 251.50 is never stated; a model that reports
    the difference has calculated, which is precisely what it must not do. We
    keep the figure the article stated and discard the one it did not, and
    Phase 8 does the subtraction in Python -- which is where it belonged.
    """
    report = verify_facts(
        [
            FactOut(
                commodity="petrol",
                direction="up",
                magnitude=Decimal("2"),
                previous_value=Decimal("251.50"),  # not in the article
                new_value=Decimal("253.50"),       # in the article
                unit="PKR_per_litre",
                evidence="The federal government has increased the price of petrol "
                "by Rs2 per litre to Rs253.50.",
            )
        ],
        title=TITLE,
        body=ARTICLE,
    )
    assert len(report.facts) == 1
    kept = report.facts[0]
    assert kept.new_value == Decimal("253.50")
    assert kept.magnitude == Decimal("2")
    assert kept.previous_value is None
    assert any("previous_value" in dropped for dropped in report.dropped_fields)


def test_a_fact_about_a_different_article_is_dropped_entirely() -> None:
    """Not a rounding error -- the model is describing something that was not
    there, and nothing in that fact can be trusted."""
    report = _facts(
        FactOut(
            commodity="cement",
            direction="up",
            magnitude=Decimal("30"),
            unit="PKR_per_bag",
            evidence="Cement manufacturers raised the price of a bag by Rs30 "
            "across Punjab this week.",
        )
    )
    assert report.facts == []
    assert report.dropped_facts == 1
    assert "evidence sentence is not in the article" in report.reasons


def test_a_fact_with_no_evidence_is_dropped() -> None:
    """A figure with no supporting sentence cannot be checked, so it is not
    stored. The prompt asks for evidence precisely so this check can exist."""
    report = _facts(
        FactOut(commodity="petrol", direction="up", magnitude=Decimal("2"), evidence=None)
    )
    assert report.facts == []
    assert report.dropped_facts == 1


def test_a_fact_whose_only_figure_is_invented_is_dropped_entirely() -> None:
    report = _facts(
        FactOut(
            commodity="petrol",
            magnitude=Decimal("88"),
            unit="PKR_per_litre",
            evidence="The federal government has increased the price of petrol by "
            "Rs2 per litre to Rs253.50, with effect from midnight on 5 December.",
        )
    )
    assert report.facts == []
    assert report.dropped_facts == 1


# -- translated articles -----------------------------------------------------


def test_figures_are_checked_against_the_text_the_model_actually_read() -> None:
    """For a translated article that is the English translation, not the Urdu
    original. Checking an English evidence sentence against Urdu source text
    would fail every single time and would tell us nothing."""
    urdu_body = "حکومت نے پیٹرول کی قیمت میں 2 روپے فی لیٹر اضافہ کر دیا ہے۔"
    english = (
        "The government has increased the price of petrol by Rs2 per litre "
        "to Rs253.50 per litre."
    )
    report = verify_facts(
        [
            FactOut(
                commodity="petrol",
                direction="up",
                magnitude=Decimal("2"),
                unit="PKR_per_litre",
                evidence="The government has increased the price of petrol by Rs2 "
                "per litre to Rs253.50 per litre.",
            )
        ],
        title="Petrol price raised",
        body=urdu_body,
        translated_body=english,
    )
    assert len(report.facts) == 1
    assert report.facts[0].magnitude == Decimal("2")


def test_a_headline_only_article_can_still_carry_a_verified_figure() -> None:
    """Some feeds give no body at all. A figure in the headline is still a
    figure the publisher stated."""
    report = verify_facts(
        [
            FactOut(
                commodity="petrol",
                direction="up",
                magnitude=Decimal("2"),
                unit="PKR_per_litre",
                evidence="Govt raises petrol price by Rs2 for first fortnight of December",
            )
        ],
        title=TITLE,
        body=None,
    )
    assert len(report.facts) == 1

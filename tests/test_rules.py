"""Figures read by rule from formulaic reports (app/analysis/rules.py).

Every sentence here is one the trade press actually printed, so a rule
that passes reads what readers will see.
"""

from __future__ import annotations

from app.analysis.rules import (
    cotton_spot_rate,
    diesel_price,
    petrol_price,
    polyester_price,
    rupee_close,
    sentences,
)
from app.models.enums import Direction

REPORT = (
    "Cotton market: firm trend prevails. KARACHI: The local cotton market on "
    "Wednesday remained steady and the trading volume was satisfactory. "
    "The Spot Rate Committee of the Karachi Cotton Association increased the "
    "spot rate by Rs 100 per maund and closed it at Rs 15,200 per maund. "
    "Last week the spot rate had closed at Rs 15,100 per maund. "
    "In Sindh, cotton was sold at Rs 14,800 to Rs 15,600 per maund. "
    "Balochi cotton stood at Rs21,500 to Rs22,000 per maund, while polyester "
    "fibre was priced at Rs440 per kilogram."
)


def test_the_day_s_spot_rate_is_read_with_its_sentence() -> None:
    fact = cotton_spot_rate(REPORT)
    assert fact is not None
    assert fact.commodity == "cotton"
    assert fact.unit == "PKR_per_maund"
    assert fact.new_value == 15200.0
    assert fact.direction is Direction.UP
    assert fact.evidence.startswith("The Spot Rate Committee")
    assert "15,200" in fact.evidence


def test_a_new_season_rate_without_a_direction_is_still_a_reading() -> None:
    fact = cotton_spot_rate(
        "Spot rate of new season 2026-2027 fixed at Rs21,500 per maund, the committee said."
    )
    assert fact is not None
    assert fact.new_value == 21500.0
    assert fact.direction is None


def test_an_unchanged_rate_reads_as_unchanged() -> None:
    fact = cotton_spot_rate(
        "The spot rate remained unchanged at Rs 16,000 per maund in the process of trading."
    )
    assert fact is not None and fact.direction is Direction.UNCHANGED


def test_a_figure_outside_the_plausible_band_is_refused() -> None:
    assert cotton_spot_rate("The spot rate closed at Rs 152 per maund.") is None
    assert cotton_spot_rate("Prices rose; nothing about a maund here.") is None


def test_the_kca_table_gives_the_ex_gin_rate_per_maund() -> None:
    table = (
        "Cotton spot rates. The following are the KCA official spot rates for local "
        "dealings in Pak rupees.\n"
        "Rate              Ex-gin   Upcountry   Spot rate    Spot rate    Difference\n"
        "37.324 KG        18,700        280        18,980        18,980         NIL\n"
        "Equivalent\n40 KGS           20,041        300        20,341        20,341          NIL\n"
    )
    fact = cotton_spot_rate(table)
    assert fact is not None
    assert (fact.unit, fact.new_value, fact.direction) == (
        "PKR_per_maund", 18700.0, Direction.UNCHANGED,
    ), "the ex-gin rate is the spot rate; 18,980 is ex-Karachi and the model read it per kg"
    assert fact.evidence.startswith("KCA spot rate table: 37.324 KG 18,700")


def test_polyester_is_read_off_the_end_of_the_cotton_report() -> None:
    fact = polyester_price(REPORT)
    assert fact is not None
    assert (fact.commodity, fact.unit, fact.new_value) == ("polyester", "PKR_per_kg", 440.0)


def test_both_fuels_are_read_from_one_ogra_sentence() -> None:
    text = (
        "On Tuesday, the Pakistan government kept the price of petrol unchanged at "
        "Rs315 per litre and cut diesel rate by Rs4 to Rs337 per litre."
    )
    petrol = petrol_price(text)
    diesel = diesel_price(text)
    assert petrol is not None and (petrol.new_value, petrol.direction) == (315.0, Direction.UNCHANGED)
    assert diesel is not None and (diesel.new_value, diesel.direction) == (337.0, Direction.DOWN)
    assert petrol.unit == diesel.unit == "PKR_per_litre"


def test_the_fuel_s_own_figure_is_taken_not_the_change() -> None:
    text = (
        "Pakistan government decreased the price of high-speed diesel by Rs2 to Rs335 "
        "per litre, while keeping the petrol rate unchanged at Rs315 per litre."
    )
    diesel = diesel_price(text)
    assert diesel is not None and diesel.new_value == 335.0 and diesel.direction is Direction.DOWN
    petrol = petrol_price(text)
    assert petrol is not None and petrol.new_value == 315.0


def test_a_fuel_sentence_without_a_price_gives_nothing() -> None:
    assert petrol_price("The ex-depot price of petrol has been kept unchanged.") is None


def test_the_rupee_s_close_is_read_and_a_gain_is_a_lower_figure() -> None:
    fact = rupee_close(
        "KARACHI: The Pakistani rupee edged stronger on Wednesday. The local unit "
        "closed the day at 276.30, a gain of Re0.01 against the greenback."
    )
    assert fact is not None
    assert (fact.commodity, fact.unit, fact.new_value) == ("usd_pkr", "PKR_per_USD", 276.3)
    assert fact.direction is Direction.DOWN


def test_another_country_s_rupee_is_not_ours() -> None:
    assert rupee_close("Indian rupee closed at 92.10 against the dollar on Tuesday.") is None


def test_a_figure_that_cannot_be_the_price_is_not_plausible() -> None:
    from app.analysis.rules import plausible

    assert not plausible("petrol", "PKR_per_litre", 55), "a refinery margin, not a pump price"
    assert plausible("petrol", "PKR_per_litre", 315)
    assert plausible("gold", "PKR_per_tola", 400_000), "no band means no opinion"
    assert plausible("petrol", "PKR_per_litre", None)


def test_sentences_split_on_terminal_punctuation_only() -> None:
    assert sentences("Rs 1.5 lakh was paid. Then it closed. (Next.) Last") == [
        "Rs 1.5 lakh was paid.", "Then it closed.", "(Next.)", "Last",
    ]


def test_a_phutti_figure_is_filed_as_seed_cotton_not_lint() -> None:
    """The model files "phutti has risen to Rs10,700 per maund" under cotton
    because the article is about cotton; on the lint chart it reads as a
    forty percent crash beside the Rs19,000 spot rate."""
    from app.analysis.rules import settle_commodity

    assert settle_commodity("cotton", "phutti (raw cotton) has risen by Rs1,200 to Rs10,700 per maund") == "seed_cotton"
    assert settle_commodity("cotton", "The Spot Rate remained unchanged at Rs 18,700 per maund.") == "cotton"
    assert settle_commodity("cotton", "KCA spot rate table: 37.324 KG 19,000") == "cotton"
    assert settle_commodity("polyester", "phutti") == "polyester"
    assert settle_commodity(None, "phutti") is None

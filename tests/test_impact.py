"""Tests for the Business Impact Estimator.

These are the tests that make the product's central claim checkable. The
README says the language model never invents a number and that every rupee
figure a user sees is ordinary arithmetic from facts plus their own profile.
`tests/test_fact_verification.py` holds up the first half of that; this file
holds up the second.

So the important ones here are the arithmetic tests, and they are written the
way an auditor would write them: the expected figure is worked out by hand in
the test, from the numbers in the test, with the working in the assertion.
A test that called the same function to produce the expected value would pass
whatever the formula did.

The rest are about refusing well. An estimator that is wrong is worse than one
that is silent, so a good half of this file is about the paths where we decline
to answer, and about whether the sentence we show instead tells the reader what
to do next.

No database. Every formula is a pure function of plain numbers, which is the
whole reason they were written that way.
"""

from __future__ import annotations

import datetime as dt
import importlib.util
from decimal import Decimal
from pathlib import Path

import pytest

from app.impact import coefficients as dials
from app.impact.coefficients import Coefficients, defaults_for
from app.impact.engine import FORMULA_VERSION, QUANTIFIABLE_TOPICS, as_row, profile_snapshot
from app.impact.formulas import (
    FORMULAS,
    Band,
    Change,
    FactView,
    Outcome,
    change_of,
    commodity_prices,
    confidence_for,
    exchange_rate,
    fuel,
    import_duty,
    interest_rate,
    pick,
    tax,
)
from app.impact.profile import REVENUE_BANDS, exposure_of, revenue_of
from app.models.enums import (
    IMPACT_QUANTIFIABLE,
    BusinessSize,
    Confidence,
    Direction,
    RevenueRange,
    Topic,
)
from app.models.user import BusinessProfile
from app.web.templates import money, percent_of_cost, templates

MIGRATION = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "20261205_1930_impact_estimator.py"
)


# -- fixtures ----------------------------------------------------------------


def make_profile(**overrides) -> BusinessProfile:
    """A complete, ordinary small business. Overridden per test."""
    defaults = dict(
        id=1,
        user_id=1,
        industry="construction",
        size=BusinessSize.SMALL,
        revenue_range=RevenueRange.R5M_25M,
        monthly_revenue=Decimal("10000000"),
        pct_raw_materials=Decimal("40"),
        pct_fuel_transport=Decimal("20"),
        pct_energy=Decimal("10"),
        pct_labour=Decimal("25"),
        pct_other=Decimal("5"),
        pct_imported_materials=Decimal("50"),
        pct_usd_exposure=Decimal("0"),
        has_foreign_debt=False,
        borrowings=None,
        main_materials="Cement, steel rebar, diesel.",
    )
    defaults.update(overrides)
    return BusinessProfile(**defaults)


def coefficients_for(topic: Topic, industry: str = "") -> Coefficients:
    return Coefficients(defaults_for(topic, industry))


def exposure_for(topic: Topic = Topic.FUEL, **overrides):
    profile = make_profile(**overrides)
    return exposure_of(profile, coefficients_for(topic, profile.industry))


def fact(**overrides) -> FactView:
    # The direction arrives as the enum's value, because that is what
    # FactView.of stores when it flattens a row.
    defaults = dict(
        commodity="petrol", direction=Direction.UP.value, unit="pkr_per_litre"
    )
    defaults.update(overrides)
    return FactView(**defaults)


# -- the two lists that have to agree ----------------------------------------


def test_the_topics_with_formulas_match_the_ones_the_product_advertises() -> None:
    """`IMPACT_QUANTIFIABLE` drives the topic seed data and the interface;
    `FORMULAS` decides what is actually computed. A topic in the first and not
    the second promises a figure that never arrives."""
    assert QUANTIFIABLE_TOPICS == IMPACT_QUANTIFIABLE


def test_the_seeded_coefficients_match_the_ones_the_code_ships_with() -> None:
    """The migration carries a frozen copy of DEFAULTS, because a migration
    has to keep working after the code has moved on. This is what stops the
    copy drifting: the database would then be seeded with one set of numbers
    while the fallback used another, and nobody would notice until two
    deployments disagreed about what a fuel rise costs."""
    spec = importlib.util.spec_from_file_location("impact_migration", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    seeded = {
        (Topic[topic], key, industry): (low, high, unit, description, note)
        for topic, key, industry, low, high, unit, description, note in module.COEFFICIENTS
    }
    shipped = {
        (item.topic, item.key, item.industry): (
            item.low, item.high, item.unit, item.description, item.source_note
        )
        for item in dials.DEFAULTS
    }
    assert seeded == shipped


def test_every_coefficient_a_formula_asks_for_has_a_default() -> None:
    """A dial with no default falls back to 1.0, which silently produces a
    figure with no uncertainty at all -- the one output this product must
    never produce."""
    for topic in FORMULAS:
        available = defaults_for(topic, "construction")
        assert "cost_to_revenue" in available, topic
        assert len(available) >= 2, f"{topic} has no dial of its own"


# -- reading a fact ----------------------------------------------------------


def test_a_before_and_after_gives_both_a_percentage_and_points() -> None:
    change = change_of(fact(previous_value=251.50, new_value=253.50))
    assert change.points == pytest.approx(2.0)
    assert change.relative == pytest.approx(2.0 / 251.50)


def test_the_before_and_after_wins_over_a_stated_magnitude() -> None:
    """verify.py throws away any figure the model worked out for itself, so
    the two prices are the numbers that were really in the article. The
    subtraction belongs here, in Python."""
    change = change_of(
        fact(previous_value=100.0, new_value=110.0, magnitude=99.0, direction="down")
    )
    assert change.points == pytest.approx(10.0)


def test_a_magnitude_in_percent_is_read_as_a_relative_change() -> None:
    change = change_of(fact(magnitude=5.0, unit="percent", direction="up"))
    assert change.relative == pytest.approx(0.05)


def test_basis_points_are_hundredths_of_a_point() -> None:
    change = change_of(fact(commodity="policy rate", magnitude=100, unit="bps", direction="up"))
    assert change.points == pytest.approx(1.0)


def test_a_direction_of_down_makes_the_change_negative() -> None:
    change = change_of(fact(magnitude=5.0, unit="percent", direction="down"))
    assert change.relative == pytest.approx(-0.05)


def test_a_magnitude_with_no_direction_is_not_guessed_at() -> None:
    """"Sales tax changed by two points" could go either way, and picking one
    is exactly what this product does not do."""
    assert change_of(fact(magnitude=5.0, unit="percent", direction=None)) is None


def test_an_absolute_amount_with_no_base_is_not_a_percentage_of_anything() -> None:
    change = change_of(fact(magnitude=9.5, unit="pkr_per_litre", direction="up"))
    assert change.relative is None
    assert change.points is None


def test_unchanged_is_a_change_of_zero_rather_than_nothing_to_say() -> None:
    change = change_of(fact(direction="unchanged"))
    assert change.is_zero


def test_a_fact_that_cannot_answer_does_not_block_one_that_can() -> None:
    """Diesel quoted with no previous price must not stop us using the petrol
    price quoted with one. Otherwise the reader is told we cannot estimate
    something we plainly can."""
    facts = [
        fact(commodity="diesel", new_value=256.75),
        fact(commodity="petrol", previous_value=251.50, new_value=253.50),
    ]
    chosen = pick(facts, ("diesel", "petrol"), needs="relative")
    assert chosen.commodity == "petrol"


# -- the profile -------------------------------------------------------------


def test_an_exact_revenue_figure_is_preferred_to_the_band() -> None:
    value, exact, _ = revenue_of(make_profile(monthly_revenue=Decimal("7500000")))
    assert value == 7_500_000
    assert exact


def test_a_revenue_band_collapses_to_its_geometric_middle() -> None:
    """Geometric, not arithmetic. Firm sizes are spread roughly log-normally,
    so the arithmetic middle of a 5-to-25 million band sits well above the
    typical member of it -- and would overstate every rupee figure we show
    that business."""
    value, exact, basis = revenue_of(
        make_profile(monthly_revenue=None, revenue_range=RevenueRange.R5M_25M)
    )
    low, high = REVENUE_BANDS[RevenueRange.R5M_25M]
    assert value == pytest.approx((low * high) ** 0.5)
    assert value < (low + high) / 2
    assert not exact
    assert "middle" in basis


def test_declining_to_say_what_you_turn_over_is_allowed() -> None:
    exposure = exposure_for(
        monthly_revenue=None, revenue_range=RevenueRange.UNDISCLOSED
    )
    assert not exposure.knows_money
    assert any("not told us what you turn over" in line for line in exposure.assumptions)


def test_dollar_exposure_falls_back_to_the_imported_materials_answer() -> None:
    """Most people answer "how much of your materials is imported" and skip
    "how much of your total cost is in dollars". Reading both is kinder than
    punishing somebody for filling in the easier one."""
    exposure = exposure_for(
        pct_usd_exposure=Decimal("0"),
        pct_raw_materials=Decimal("40"),
        pct_imported_materials=Decimal("50"),
    )
    assert exposure.import_share_of_cost == pytest.approx(0.20)


def test_an_explicit_dollar_answer_wins_when_it_is_larger() -> None:
    exposure = exposure_for(
        pct_usd_exposure=Decimal("35"),
        pct_raw_materials=Decimal("40"),
        pct_imported_materials=Decimal("50"),
    )
    assert exposure.import_share_of_cost == pytest.approx(0.35)


def test_a_cost_mix_that_does_not_add_up_is_reported_rather_than_rejected() -> None:
    """A user who types 95 should finish the form, not fight it. The
    shortfall becomes an assumption on the card instead."""
    # 40 + 20 + 10 + 20 + 0 = 90. Anything from 95 to 105 is treated as fine,
    # here and on the settings form, so the test sits clearly outside that.
    exposure = exposure_for(pct_labour=Decimal("20"), pct_other=Decimal("0"))
    assert exposure.cost_mix_total == pytest.approx(90)
    assert any("low side" in line for line in exposure.assumptions)


def test_a_cost_mix_over_a_hundred_is_reported_too() -> None:
    exposure = exposure_for(pct_other=Decimal("20"))  # 115
    assert any("high side" in line for line in exposure.assumptions)


def test_a_missing_profile_is_not_an_error() -> None:
    exposure = exposure_of(None, coefficients_for(Topic.FUEL))
    assert not exposure.knows_money
    assert not exposure.has_cost_mix


# -- fuel --------------------------------------------------------------------


def test_a_fuel_rise_is_worked_out_by_hand() -> None:
    """The arithmetic, in full, from the numbers in this test:

        the price moved 2.00 on 250.00          = 0.8%
        fuel and transport are 20% of cost      = 0.16% of cost
        between 45% and 70% of that line moves  = 0.072% to 0.112%
        monthly cost is 10,000,000 x 0.86       = 8,600,000
        so the answer is                        = Rs 6,192 to Rs 9,632
    """
    exposure = exposure_for(
        monthly_revenue=Decimal("10000000"), pct_fuel_transport=Decimal("20")
    )
    outcome = fuel(
        [fact(commodity="diesel", previous_value=250.0, new_value=252.0)],
        exposure,
        coefficients_for(Topic.FUEL, "construction"),
    )

    assert outcome.estimated
    assert outcome.pct_of_cost.low == pytest.approx(0.008 * 0.20 * 0.45)
    assert outcome.pct_of_cost.high == pytest.approx(0.008 * 0.20 * 0.70)
    assert outcome.money.low == pytest.approx(6192.0)
    assert outcome.money.high == pytest.approx(9632.0)


def test_a_haulier_feels_a_fuel_rise_harder_than_a_factory() -> None:
    """The one industry-specific dial in the table. Fuel is a far larger share
    of a haulier's cost line, so the same profile in logistics must come out
    above the same profile in construction."""
    facts = [fact(commodity="diesel", previous_value=250.0, new_value=252.0)]

    factory = fuel(
        facts,
        exposure_for(industry="construction"),
        coefficients_for(Topic.FUEL, "construction"),
    )
    haulier = fuel(
        facts,
        exposure_for(industry="logistics and transport"),
        coefficients_for(Topic.FUEL, "logistics and transport"),
    )
    assert haulier.money.high > factory.money.high


def test_a_fuel_cut_comes_out_as_a_saving_the_right_way_round() -> None:
    """A negative factor swaps the ends of a band. Without putting them back
    in order the card reads "between Rs 0 and minus Rs 4,000"."""
    outcome = fuel(
        [fact(commodity="diesel", direction="down", previous_value=250.0, new_value=245.0)],
        exposure_for(),
        coefficients_for(Topic.FUEL, "construction"),
    )
    assert outcome.money.low <= outcome.money.high
    assert outcome.money.high < 0, "a price cut is a saving, not a cost"


def test_a_fuel_price_with_no_previous_figure_refuses_and_says_why() -> None:
    outcome = fuel(
        [fact(commodity="diesel", magnitude=9.5, unit="pkr_per_litre")],
        exposure_for(),
        coefficients_for(Topic.FUEL, "construction"),
    )
    assert not outcome.estimated
    assert "not the price it changed from" in outcome.unestimable_reason


def test_fuel_without_a_cost_mix_asks_for_the_one_thing_it_needs() -> None:
    """The reason has to name the question, not say "your profile is
    incomplete" -- which tells a reader nothing about what to do."""
    outcome = fuel(
        [fact(commodity="diesel", previous_value=250.0, new_value=252.0)],
        exposure_for(pct_fuel_transport=Decimal("0")),
        coefficients_for(Topic.FUEL, "construction"),
    )
    assert not outcome.estimated
    assert "fuel and transport" in outcome.unestimable_reason
    assert "settings" in outcome.unestimable_reason


def test_fuel_prices_held_is_an_answer_rather_than_a_refusal() -> None:
    outcome = fuel(
        [fact(commodity="diesel", direction="unchanged", previous_value=250.0, new_value=250.0)],
        exposure_for(),
        coefficients_for(Topic.FUEL, "construction"),
    )
    assert outcome.estimated
    assert outcome.money.is_zero
    assert outcome.confidence == Confidence.HIGH


def test_an_effective_date_becomes_the_first_thing_to_do_about_it() -> None:
    outcome = fuel(
        [
            fact(
                commodity="diesel",
                previous_value=250.0,
                new_value=252.0,
                effective_date=dt.date(2026, 12, 16),
            )
        ],
        exposure_for(),
        coefficients_for(Topic.FUEL, "construction"),
    )
    assert "16 December 2026" in outcome.actions[0]


# -- exchange rate -----------------------------------------------------------


def test_a_weaker_rupee_is_a_cost_and_a_stronger_one_is_a_saving() -> None:
    dials_fx = coefficients_for(Topic.EXCHANGE_RATE)
    exposure = exposure_for(Topic.EXCHANGE_RATE)

    weaker = exchange_rate(
        [fact(commodity="usd pkr", unit="pkr_per_usd", previous_value=280.0, new_value=285.0)],
        exposure,
        dials_fx,
    )
    stronger = exchange_rate(
        [
            fact(
                commodity="usd pkr", unit="pkr_per_usd", direction="down",
                previous_value=285.0, new_value=280.0,
            )
        ],
        exposure,
        dials_fx,
    )
    assert weaker.money.low > 0
    assert stronger.money.high < 0


def test_the_exchange_rate_formula_is_worked_out_by_hand() -> None:
    """
        the rate moved 5.00 on 280.00                 = 1.7857%
        imported materials are 40% x 50% of cost      = 20% of cost
        between 55% and 100% of the move lands        = 0.1964% to 0.3571%
        monthly cost is 10,000,000 x 0.86             = 8,600,000
        so the answer is                              = Rs 16,890 to Rs 30,714
    """
    outcome = exchange_rate(
        [fact(commodity="usd pkr", unit="pkr_per_usd", previous_value=280.0, new_value=285.0)],
        exposure_for(Topic.EXCHANGE_RATE),
        coefficients_for(Topic.EXCHANGE_RATE),
    )
    expected_low = (5.0 / 280.0) * 0.20 * 0.55 * 8_600_000
    expected_high = (5.0 / 280.0) * 0.20 * 1.00 * 8_600_000
    assert outcome.money.low == pytest.approx(expected_low)
    assert outcome.money.high == pytest.approx(expected_high)


def test_foreign_currency_debt_is_mentioned_rather_than_priced() -> None:
    """We know they have it; we do not know how much. Saying so is better than
    either ignoring it or inventing a figure for it."""
    outcome = exchange_rate(
        [fact(commodity="usd pkr", unit="pkr_per_usd", previous_value=280.0, new_value=285.0)],
        exposure_for(Topic.EXCHANGE_RATE, has_foreign_debt=True),
        coefficients_for(Topic.EXCHANGE_RATE),
    )
    assert any("what you owe" in line for line in outcome.assumptions)


def test_a_business_that_imports_nothing_is_told_so_plainly() -> None:
    outcome = exchange_rate(
        [fact(commodity="usd pkr", unit="pkr_per_usd", previous_value=280.0, new_value=285.0)],
        exposure_for(
            Topic.EXCHANGE_RATE,
            pct_imported_materials=Decimal("0"),
            pct_usd_exposure=Decimal("0"),
        ),
        coefficients_for(Topic.EXCHANGE_RATE),
    )
    assert not outcome.estimated
    assert "imported" in outcome.unestimable_reason


# -- interest rate -----------------------------------------------------------


def test_a_rate_decision_without_a_borrowings_figure_refuses() -> None:
    """The one thing in this product that genuinely cannot be inferred from
    anything else we hold. A cost mix says what a business spends, not what it
    owes, and assuming a figure would be inventing one."""
    outcome = interest_rate(
        [fact(commodity="policy rate", unit="percent", previous_value=22.0, new_value=20.0)],
        exposure_for(Topic.INTEREST_RATE_SBP, borrowings=None),
        coefficients_for(Topic.INTEREST_RATE_SBP),
    )
    assert not outcome.estimated
    assert "owe the bank" in outcome.unestimable_reason


def test_a_rate_rise_is_worked_out_by_hand() -> None:
    """
        the rate rose 1.00 point on borrowings of 12,000,000
        a year of that is 12,000,000 x 1% = 120,000, so a month is 10,000
        between 50% and 100% of the facility reprices
        so the answer is Rs 5,000 to Rs 10,000 a month
    """
    outcome = interest_rate(
        [fact(commodity="policy rate", unit="percent", previous_value=20.0, new_value=21.0)],
        exposure_for(Topic.INTEREST_RATE_SBP, borrowings=Decimal("12000000")),
        coefficients_for(Topic.INTEREST_RATE_SBP),
    )
    assert outcome.money.low == pytest.approx(5000.0)
    assert outcome.money.high == pytest.approx(10000.0)


def test_a_rate_cut_saves_money() -> None:
    outcome = interest_rate(
        [
            fact(
                commodity="policy rate", unit="percent", direction="down",
                previous_value=21.0, new_value=20.0,
            )
        ],
        exposure_for(Topic.INTEREST_RATE_SBP, borrowings=Decimal("12000000")),
        coefficients_for(Topic.INTEREST_RATE_SBP),
    )
    assert outcome.money.high < 0
    assert outcome.money.low <= outcome.money.high


def test_the_bank_holding_the_rate_costs_exactly_nothing() -> None:
    """Real news with a real answer of zero. Reporting that confidently beats
    refusing to say anything."""
    outcome = interest_rate(
        [fact(commodity="policy rate", unit="percent", direction="unchanged",
              previous_value=20.0, new_value=20.0)],
        exposure_for(Topic.INTEREST_RATE_SBP, borrowings=None),
        coefficients_for(Topic.INTEREST_RATE_SBP),
    )
    assert outcome.estimated, "a hold needs no borrowings figure to price"
    assert outcome.money.is_zero


# -- duty and tax ------------------------------------------------------------


def test_a_duty_rise_is_worked_out_by_hand_and_admits_it_may_be_nil() -> None:
    """
        duty rose 5 points
        imported materials are 40% x 50% of cost = 20% of cost
        the notification covers 15% to 60% of what they import
        so 5% x 20% x 0.15 = 0.15% of cost, to 5% x 20% x 0.60 = 0.60%
    """
    outcome = import_duty(
        [fact(commodity="steel", unit="percentage_points", magnitude=5.0, direction="up")],
        exposure_for(Topic.IMPORT_DUTY_CUSTOMS),
        coefficients_for(Topic.IMPORT_DUTY_CUSTOMS),
    )
    assert outcome.pct_of_cost.low == pytest.approx(0.05 * 0.20 * 0.15)
    assert outcome.pct_of_cost.high == pytest.approx(0.05 * 0.20 * 0.60)
    assert outcome.confidence == Confidence.LOW
    assert any("nothing at all" in line for line in outcome.assumptions)


def test_a_tax_rise_is_priced_against_turnover_not_against_costs() -> None:
    """A sales tax rate multiplies what you invoice, not what you buy."""
    outcome = tax(
        [fact(commodity="sales tax", unit="percentage_points", magnitude=1.0, direction="up")],
        exposure_for(Topic.TAX_FBR, monthly_revenue=Decimal("10000000")),
        coefficients_for(Topic.TAX_FBR),
    )
    assert outcome.money.low == pytest.approx(0.01 * 0.20 * 10_000_000)
    assert outcome.money.high == pytest.approx(0.01 * 0.60 * 10_000_000)


def test_a_tax_change_still_gives_a_share_of_cost_without_a_revenue_figure() -> None:
    """The revenue cancels out of the percentage, so somebody who declines to
    say what they turn over still gets a usable answer rather than nothing."""
    outcome = tax(
        [fact(commodity="sales tax", unit="percentage_points", magnitude=1.0, direction="up")],
        exposure_for(
            Topic.TAX_FBR,
            monthly_revenue=None,
            revenue_range=RevenueRange.UNDISCLOSED,
        ),
        coefficients_for(Topic.TAX_FBR),
    )
    assert outcome.estimated
    assert outcome.money is None
    assert outcome.pct_of_cost.low > 0


# -- commodities -------------------------------------------------------------


def test_a_commodity_the_business_does_not_buy_is_refused_by_name() -> None:
    """"Palm oil is not one of the materials you told us you buy" is a far
    more useful sentence than "not applicable", and it is actionable: the
    reader can add it if we are wrong."""
    outcome = commodity_prices(
        [fact(commodity="palm oil", previous_value=250.0, new_value=270.0)],
        exposure_for(Topic.COMMODITY_PRICES),
        coefficients_for(Topic.COMMODITY_PRICES),
    )
    assert not outcome.estimated
    assert "Palm oil" in outcome.unestimable_reason
    assert "settings" in outcome.unestimable_reason


def test_a_commodity_the_business_does_buy_is_priced() -> None:
    outcome = commodity_prices(
        [fact(commodity="cement", previous_value=1000.0, new_value=1100.0)],
        exposure_for(Topic.COMMODITY_PRICES),
        coefficients_for(Topic.COMMODITY_PRICES),
    )
    assert outcome.estimated
    assert outcome.pct_of_cost.low == pytest.approx(0.10 * 0.40 * 0.15)


def test_the_commodity_that_matters_is_chosen_over_the_one_that_does_not() -> None:
    outcome = commodity_prices(
        [
            fact(commodity="palm oil", previous_value=250.0, new_value=270.0),
            fact(commodity="cement", previous_value=1000.0, new_value=1100.0),
        ],
        exposure_for(Topic.COMMODITY_PRICES),
        coefficients_for(Topic.COMMODITY_PRICES),
    )
    assert outcome.estimated
    assert "cement" in outcome.explanation.lower()


# -- confidence --------------------------------------------------------------


def test_nothing_the_shipped_dials_produce_claims_high_confidence() -> None:
    """Deliberate. Every computed estimate rests on a cost base we assumed,
    and the narrowest dial we ship is still 0.45 to 0.70. HIGH is reachable
    only once somebody has tuned a dial from real figures -- which is what
    makes the badge mean something when it appears."""
    outcome = fuel(
        [fact(commodity="diesel", previous_value=250.0, new_value=252.0)],
        exposure_for(),
        coefficients_for(Topic.FUEL, "construction"),
    )
    assert outcome.confidence == Confidence.MEDIUM


def test_an_inferred_change_or_a_thin_profile_drops_confidence_to_low() -> None:
    narrow = Band(1.0, 1.1)
    assert confidence_for(exact_change=True, band=narrow, profile_complete=True) == (
        Confidence.HIGH
    )
    assert confidence_for(exact_change=False, band=narrow, profile_complete=True) == (
        Confidence.LOW
    )
    assert confidence_for(exact_change=True, band=narrow, profile_complete=False) == (
        Confidence.LOW
    )


def test_a_very_wide_band_is_low_confidence_however_it_was_reached() -> None:
    assert confidence_for(
        exact_change=True, band=Band(1.0, 10.0), profile_complete=True
    ) == Confidence.LOW


# -- bands -------------------------------------------------------------------


def test_scaling_a_band_by_a_negative_number_puts_it_back_in_order() -> None:
    assert Band(2.0, 5.0).scaled(-1).low == -5.0
    assert Band(2.0, 5.0).scaled(-1).high == -2.0


def test_a_band_around_zero_has_no_relative_width_rather_than_dividing_by_it() -> None:
    assert Band(0.0, 0.0).relative_width == 0.0


# -- every formula refuses rather than raising -------------------------------


@pytest.mark.parametrize("topic", sorted(FORMULAS, key=lambda item: item.value))
def test_no_formula_raises_on_nothing_at_all(topic: Topic) -> None:
    """The estimator runs on a user-facing page. A fact the model extracted
    oddly, a profile with every box empty -- neither may produce a stack trace
    where an honest refusal belongs."""
    outcome = FORMULAS[topic]([], exposure_of(None, coefficients_for(topic)), coefficients_for(topic))
    assert not outcome.estimated
    assert outcome.unestimable_reason


@pytest.mark.parametrize("topic", sorted(FORMULAS, key=lambda item: item.value))
def test_no_formula_raises_on_a_fact_full_of_holes(topic: Topic) -> None:
    junk = [
        FactView(commodity="", direction=None, magnitude=None, unit=""),
        FactView(commodity="petrol", direction="sideways", magnitude=0.0, unit="??"),
        FactView(commodity="usd pkr", direction="up", previous_value=0.0, new_value=0.0),
    ]
    outcome = FORMULAS[topic](junk, exposure_for(topic), coefficients_for(topic))
    assert isinstance(outcome, Outcome)


@pytest.mark.parametrize("topic", sorted(FORMULAS, key=lambda item: item.value))
def test_an_estimate_always_carries_its_assumptions(topic: Topic) -> None:
    """An estimate without its assumptions is not honest, so a formula that
    produced a figure and no assumptions would be a bug rather than a style
    problem."""
    answers = {
        Topic.FUEL: fact(commodity="diesel", previous_value=250.0, new_value=252.0),
        Topic.EXCHANGE_RATE: fact(
            commodity="usd pkr", unit="pkr_per_usd", previous_value=280.0, new_value=285.0
        ),
        Topic.INTEREST_RATE_SBP: fact(
            commodity="policy rate", unit="percent", previous_value=20.0, new_value=21.0
        ),
        Topic.IMPORT_DUTY_CUSTOMS: fact(
            commodity="steel", unit="percentage_points", magnitude=5.0, direction="up"
        ),
        Topic.TAX_FBR: fact(
            commodity="sales tax", unit="percentage_points", magnitude=1.0, direction="up"
        ),
        Topic.COMMODITY_PRICES: fact(
            commodity="cement", previous_value=1000.0, new_value=1100.0
        ),
    }
    outcome = FORMULAS[topic](
        [answers[topic]],
        exposure_for(topic, borrowings=Decimal("12000000")),
        coefficients_for(topic, "construction"),
    )
    assert outcome.estimated, outcome.unestimable_reason
    assert outcome.assumptions


# -- the audit trail ---------------------------------------------------------


def test_the_facts_used_are_copied_in_full_including_the_evidence() -> None:
    """Copied, not referenced. Months later the row has to explain itself
    without a join to an article that may since have been re-analysed."""
    outcome = fuel(
        [
            fact(
                commodity="diesel", previous_value=250.0, new_value=252.0,
                fact_id=99, evidence="Diesel was raised by Rs2 to Rs252.",
            )
        ],
        exposure_for(),
        coefficients_for(Topic.FUEL, "construction"),
    )
    assert outcome.facts_used[0]["evidence"] == "Diesel was raised by Rs2 to Rs252."
    assert outcome.facts_used[0]["id"] == 99


def test_only_the_profile_fields_that_change_an_answer_are_snapshotted() -> None:
    """Including the company name would invalidate every estimate a user has
    whenever they fixed a typo in it."""
    snapshot = profile_snapshot(make_profile())
    assert "pct_fuel_transport" in snapshot
    assert "borrowings" in snapshot
    assert "company_name" not in snapshot


def test_an_outcome_becomes_a_row_without_touching_a_database() -> None:
    outcome = fuel(
        [fact(commodity="diesel", previous_value=250.0, new_value=252.0)],
        exposure_for(),
        coefficients_for(Topic.FUEL, "construction"),
    )
    row = as_row(outcome, Topic.FUEL)
    assert row.formula_version == FORMULA_VERSION
    assert float(row.impact_low_amount) == pytest.approx(outcome.money.low)
    # Stored as a fraction, not as 0-100.
    assert float(row.impact_low_pct) < 1


# -- the batch pass asks only for what it can price --------------------------


class _Compiling:
    """A session that compiles the batch query for PostgreSQL and returns
    nothing. The rows are not the point; the WHERE clause is."""

    def __init__(self) -> None:
        self.statements: list[str] = []

    def execute(self, statement, *args, **kwargs):
        from sqlalchemy.dialects import postgresql

        self.statements.append(str(statement.compile(dialect=postgresql.dialect())))
        return self

    def all(self):
        return []

    def commit(self) -> None:
        return None


def test_the_batch_pass_filters_by_topic_in_the_query_not_afterwards() -> None:
    """A match on a topic with no formula never gets an estimate row, so it
    answered the "no estimate yet" query every time. Once more than `limit`
    recent matches were like that they filled every slot, and the fuel
    revisions behind them were never reached. The topic test belongs in the
    SQL, and it has to honour the admin's correction the way
    `effective_topic` does."""
    from app.impact.engine import run_estimates

    db = _Compiling()
    run_estimates(db)

    sql = db.statements[0]
    assert "coalesce(articles.override_topic, articles.topic) IN" in sql, sql


# -- how the figures are written -------------------------------------------


@pytest.mark.parametrize(
    "value,expected",
    [
        (None, "—"),
        (0, "Rs 0"),
        (940, "Rs 940"),
        (6192, "Rs 6,200"),
        (420_000, "Rs 4.2 lakh"),
        (13_000_000, "Rs 1.3 crore"),
        (-6192, "−Rs 6,200"),
    ],
)
def test_money_is_written_the_way_it_is_read_in_pakistan(value, expected: str) -> None:
    """Lakh and crore above a hundred thousand, and never more than three
    significant figures -- every one of these is an estimate carrying a band
    of thirty per cent, and printing Rs 6,192.37 would claim a precision the
    arithmetic does not have.

    No currency passed, which is the filter's Pakistani default. The same
    figures in a Gulf currency are covered in `tests/test_countries.py`."""
    assert money(value) == expected


@pytest.mark.parametrize(
    "value,expected",
    [(None, "—"), (0, "0%"), (0.0006, "0.06%"), (0.012, "1.2%"), (0.25, "25%"), (0.00001, "under 0.01%")],
)
def test_a_share_of_cost_keeps_enough_places_to_still_be_a_range(value, expected: str) -> None:
    """A fuel revision often lands at a tenth of a per cent of total costs,
    and "0.1% to 0.1%" is not a range."""
    assert percent_of_cost(value) == expected


# -- the component ---------------------------------------------------------


def render_impact(estimate) -> str:
    return templates.env.get_template("components/ui.html").module.impact(estimate)


def test_the_card_always_carries_the_disclaimer() -> None:
    """Part of the component rather than something each page has to remember,
    because a page that forgets it publishes a number that reads as a fact."""
    outcome = fuel(
        [fact(commodity="diesel", previous_value=250.0, new_value=252.0)],
        exposure_for(),
        coefficients_for(Topic.FUEL, "construction"),
    )
    html = render_impact(as_row(outcome, Topic.FUEL))
    assert "not financial advice" in html


def test_the_card_shows_the_assumptions_without_a_toggle() -> None:
    """Above the fold, in full. Nobody opens the toggle."""
    outcome = fuel(
        [fact(commodity="diesel", previous_value=250.0, new_value=252.0)],
        exposure_for(),
        coefficients_for(Topic.FUEL, "construction"),
    )
    html = render_impact(as_row(outcome, Topic.FUEL))
    assert "What we assumed" in html
    assert "<details" not in html


def test_the_card_never_collapses_the_range_to_one_number() -> None:
    outcome = fuel(
        [fact(commodity="diesel", previous_value=250.0, new_value=252.0)],
        exposure_for(),
        coefficients_for(Topic.FUEL, "construction"),
    )
    html = render_impact(as_row(outcome, Topic.FUEL))
    assert "–" in html, "the two ends of the band are both shown"
    assert "a month" in html


def test_the_card_words_a_saving_as_a_saving() -> None:
    outcome = fuel(
        [fact(commodity="diesel", direction="down", previous_value=250.0, new_value=245.0)],
        exposure_for(),
        coefficients_for(Topic.FUEL, "construction"),
    )
    html = render_impact(as_row(outcome, Topic.FUEL))
    assert "may save you" in html
    assert "−Rs" not in html, "the minus sign is carried by the words, not the figure"


def test_the_card_shows_a_share_of_cost_when_rupees_are_impossible() -> None:
    outcome = tax(
        [fact(commodity="sales tax", unit="percentage_points", magnitude=1.0, direction="up")],
        exposure_for(
            Topic.TAX_FBR, monthly_revenue=None, revenue_range=RevenueRange.UNDISCLOSED
        ),
        coefficients_for(Topic.TAX_FBR),
    )
    html = render_impact(as_row(outcome, Topic.TAX_FBR))
    assert "of your monthly costs" in html
    assert "Rs" not in html.split("impact__range")[1][:200]


def test_the_card_offers_a_way_to_fix_a_refusal_that_is_our_fault() -> None:
    outcome = fuel(
        [fact(commodity="diesel", previous_value=250.0, new_value=252.0)],
        exposure_for(pct_fuel_transport=Decimal("0")),
        coefficients_for(Topic.FUEL, "construction"),
    )
    html = render_impact(as_row(outcome, Topic.FUEL))
    assert "/settings#costs" in html


def test_the_card_says_nothing_rather_than_zero_when_nothing_changed() -> None:
    outcome = interest_rate(
        [fact(commodity="policy rate", unit="percent", direction="unchanged",
              previous_value=20.0, new_value=20.0)],
        exposure_for(Topic.INTEREST_RATE_SBP),
        coefficients_for(Topic.INTEREST_RATE_SBP),
    )
    html = render_impact(as_row(outcome, Topic.INTEREST_RATE_SBP))
    assert "Nothing" in html


def test_change_is_a_plain_value_object() -> None:
    """Guards the two-form contract the formulas rely on: a fact can yield a
    relative change, a change in points, both, or neither."""
    assert Change().relative is None and Change().points is None


def test_owing_the_bank_nothing_is_a_different_answer_from_not_saying() -> None:
    """Null and zero must stay apart all the way through. "We have not asked
    you" is a refusal with a link to the form; "I owe nothing" is an estimate
    of exactly nothing, and telling somebody debt-free that we cannot work out
    what a rate rise costs them would be absurd."""
    held = fact(commodity="policy rate", unit="percent", previous_value=20.0, new_value=21.0)
    dials_rate = coefficients_for(Topic.INTEREST_RATE_SBP)

    silent = interest_rate(
        [held], exposure_for(Topic.INTEREST_RATE_SBP, borrowings=None), dials_rate
    )
    debt_free = interest_rate(
        [held],
        exposure_for(Topic.INTEREST_RATE_SBP, borrowings=Decimal("0")),
        dials_rate,
    )

    assert not silent.estimated
    assert debt_free.estimated and debt_free.money.is_zero


def test_a_share_of_cost_is_available_even_for_a_business_we_know_nothing_about() -> None:
    """The cost ratio belongs to the coefficient, not to the business, so a
    formula whose answer does not depend on revenue still works without a
    profile at all."""
    outcome = tax(
        [fact(commodity="sales tax", unit="percentage_points", magnitude=1.0, direction="up")],
        exposure_of(None, coefficients_for(Topic.TAX_FBR)),
        coefficients_for(Topic.TAX_FBR),
    )
    assert outcome.estimated
    assert outcome.money is None
    assert outcome.pct_of_cost.low > 0


# -- the headline shape Pakistani papers actually use ------------------------


def test_the_base_price_is_derived_when_only_the_new_one_is_stated() -> None:
    """"Petrol up Rs2 to Rs313" is how a fuel revision is written almost every
    time, and Rs 311 appears nowhere in that sentence -- so the model cannot
    report it and verify.py would discard it if it tried. Both numbers we do
    have were read from the article; the subtraction between them is ours.

    Found by running the real pipeline over a real Business Recorder story,
    where the estimator refused the commonest headline it will ever see.
    """
    change = change_of(
        fact(commodity="petrol", direction="up", magnitude=2.0,
             unit="pkr_per_litre", new_value=313.0)
    )
    assert change.relative == pytest.approx(2.0 / 311.0)
    assert change.points == pytest.approx(2.0)


def test_a_derived_base_prices_a_real_fuel_revision() -> None:
    outcome = fuel(
        [fact(commodity="petrol", direction="up", magnitude=2.0,
              unit="pkr_per_litre", new_value=313.0)],
        exposure_for(),
        coefficients_for(Topic.FUEL, "construction"),
    )
    assert outcome.estimated, outcome.unestimable_reason
    assert outcome.money.low > 0


def test_a_cut_derives_its_base_upwards() -> None:
    """Diesel "down Re1 to Rs341" came from Rs 342, not Rs 340."""
    change = change_of(
        fact(commodity="diesel", direction="down", magnitude=1.0,
             unit="pkr_per_litre", new_value=341.0)
    )
    assert change.points == pytest.approx(-1.0)
    assert change.relative == pytest.approx(-1.0 / 342.0)


def test_a_percentage_magnitude_never_derives_a_base_by_subtraction() -> None:
    """"Petrol rose 5% to Rs313" and "the rate rose 5 points to 21%" arrive as
    the same three fields and mean different arithmetic. Subtracting 5 from
    313 would be a guess, so the percent case is left alone and the formula
    refuses instead."""
    change = change_of(
        fact(commodity="petrol", direction="up", magnitude=5.0,
             unit="percent", new_value=313.0)
    )
    assert change.relative == pytest.approx(0.05), "read as a relative move"
    assert change.points != pytest.approx(313.0 - 5.0)


def test_percentage_points_are_safe_to_subtract() -> None:
    """A point is an absolute step on a scale that happens to be percent, so
    a rate "raised one point to 21%" did come from 20%."""
    change = change_of(
        fact(commodity="policy rate", direction="up", magnitude=1.0,
             unit="percentage_points", new_value=21.0)
    )
    assert change.points == pytest.approx(1.0)


def _range_in(html: str) -> list[int]:
    """The two rupee figures in the headline range, as numbers."""
    import re

    start = html.index("impact__range")
    return [
        int(value.replace(",", ""))
        for value in re.findall(r"Rs ([\d,]+)", html[start : start + 300])
    ]


def test_a_saving_still_reads_smallest_first() -> None:
    """A saving is a negative band, so dropping the sign reverses its ends.
    Printed in stored order it reads "Rs 3,800 to Rs 2,400", which looks like
    a mistake and undermines the figure beside it.

    Found by looking at a real alert page for a diesel price cut.
    """
    outcome = fuel(
        [fact(commodity="diesel", direction="down", previous_value=342.0, new_value=341.0)],
        exposure_for(),
        coefficients_for(Topic.FUEL, "construction"),
    )
    assert outcome.money.high < 0, "this is a saving"

    html = render_impact(as_row(outcome, Topic.FUEL))
    numbers = _range_in(html)
    assert len(numbers) == 2, html
    assert numbers[0] <= numbers[1], f"range reads backwards: {numbers}"


def test_a_cost_also_reads_smallest_first() -> None:
    outcome = fuel(
        [fact(commodity="diesel", previous_value=250.0, new_value=252.0)],
        exposure_for(),
        coefficients_for(Topic.FUEL, "construction"),
    )
    html = render_impact(as_row(outcome, Topic.FUEL))
    numbers = _range_in(html)
    assert numbers[0] <= numbers[1], f"range reads backwards: {numbers}"


# -- the symbol in the sentence, not just in the formatter -------------------


def test_an_explanation_quotes_a_price_in_the_currency_it_was_quoted_in() -> None:
    """A fact carries its own currency, and it is not the reader's.

    A dollar price in a Pakistani article is a dollar price. Writing "Rs" in
    front of it, which is what this explanation used to do, turns a
    quotation into a new and wrong claim.
    """
    outcome = fuel(
        [
            fact(
                commodity="diesel",
                previous_value=250.0,
                new_value=252.0,
                currency="SAR",
            )
        ],
        exposure_for(
            monthly_revenue=Decimal("10000000"), pct_fuel_transport=Decimal("20")
        ),
        coefficients_for(Topic.FUEL, "construction"),
    )

    assert "SR 250 to SR 252" in outcome.explanation
    assert "Rs" not in outcome.explanation


def test_a_borrowing_is_quoted_in_the_business_own_currency() -> None:
    """Unlike a commodity price this figure is the reader's own -- they typed
    it into their profile -- so it follows the profile rather than a fact."""
    exposure = exposure_for(
        Topic.INTEREST_RATE_SBP,
        monthly_revenue=Decimal("10000000"),
        borrowings=Decimal("4000000"),
        currency="AED",
        country="AE",
    )
    outcome = interest_rate(
        [
            fact(
                commodity="policy rate",
                previous_value=20.0,
                new_value=21.0,
                unit="percent",
            )
        ],
        exposure,
        coefficients_for(Topic.INTEREST_RATE_SBP, "construction"),
    )

    assert "AED 4,000,000" in outcome.explanation
    assert "Rs" not in outcome.explanation


def test_the_revenue_band_is_read_back_in_its_market_own_counting() -> None:
    """This sentence is an assumption shown on every estimate a business
    gets, so it is among the most-read strings in the product.

    Lakh and crore are the South Asian numbering system rather than a
    property of the rupee, so a Gulf business should see neither the symbol
    nor the counting.
    """
    from app.impact.profile import revenue_of

    # No exact figure, so `revenue_of` falls to the band -- which is the
    # branch that writes the sentence under test.
    pakistani = make_profile(
        monthly_revenue=None, revenue_range=RevenueRange.R5M_25M, currency="PKR"
    )
    gulf = make_profile(
        monthly_revenue=None,
        revenue_range=RevenueRange.R5M_25M,
        currency="SAR",
        country="SA",
    )

    _, _, pk_basis = revenue_of(pakistani)
    _, _, sa_basis = revenue_of(gulf)

    assert "lakh" in pk_basis and "Rs" in pk_basis
    assert "lakh" not in sa_basis and "crore" not in sa_basis
    assert "SR" in sa_basis

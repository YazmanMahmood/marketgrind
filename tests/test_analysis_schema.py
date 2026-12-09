"""Tests for parsing whatever Groq actually returns.

The payloads here are the shapes models really produce: a topic that is nearly
right, a list given as a comma-separated string, a date given as the word
"immediately", a number given as "Rs 9.5". The parser's job is to be forgiving
about form and unforgiving about substance -- it will fix a label, and it will
never fix a number.
"""

from __future__ import annotations

from decimal import Decimal

from app.analysis.schema import (
    MAX_FACTS,
    MAX_SUMMARY_CHARS,
    ArticleAnalysis,
    parse_analysis,
)
from app.models.enums import Category, EventType, Sentiment, Topic, Urgency

GOOD_PAYLOAD = {
    "pakistan_relevant": True,
    "relevant": True,
    "topic": "fuel",
    "category": "energy",
    "event_type": "price_change",
    "urgency": "high",
    "sentiment": "negative",
    "confidence": "high",
    "summary": "The government raised petrol by Rs2 per litre.",
    "companies": ["Pakistan State Oil"],
    "cities": [{"city": "Karachi", "province": "Sindh"}],
    "industries": ["logistics"],
    "facts": [
        {
            "commodity": "petrol",
            "direction": "up",
            "magnitude": 2,
            "unit": "PKR_per_litre",
            "new_value": 253.5,
            "effective_date": "2026-12-05",
            "evidence": "Petrol rose by Rs2 per litre to Rs253.50.",
        }
    ],
}


def test_a_well_formed_analysis_parses() -> None:
    analysis = parse_analysis(GOOD_PAYLOAD)
    assert analysis.topic == Topic.FUEL
    assert analysis.urgency == Urgency.HIGH
    assert analysis.companies == ["Pakistan State Oil"]
    assert analysis.cities[0].province == "Sindh"
    assert analysis.facts[0].magnitude == Decimal("2")
    assert analysis.coerced_fields == []


# -- labels: forgiving -------------------------------------------------------


def test_a_nearly_right_topic_falls_back_rather_than_failing_the_call() -> None:
    """Rejecting the whole analysis over a label wastes a call that was
    otherwise fine. OTHER is a real topic, not an error."""
    analysis = parse_analysis({**GOOD_PAYLOAD, "topic": "fuel_prices"})
    assert analysis.topic == Topic.OTHER
    assert analysis.relevant is True


def test_a_coerced_label_is_recorded() -> None:
    """A rising coercion rate is evidence the prompt needs work, and that
    evidence is only useful if it is kept."""
    analysis = parse_analysis({**GOOD_PAYLOAD, "topic": "fuel_prices"})
    assert any("topic=fuel_prices" in entry for entry in analysis.coerced_fields)


def test_case_and_spacing_in_a_label_are_forgiven() -> None:
    analysis = parse_analysis(
        {**GOOD_PAYLOAD, "topic": "Exchange Rate", "category": "ECONOMY"}
    )
    assert analysis.topic == Topic.EXCHANGE_RATE
    assert analysis.category == Category.ECONOMY
    # Recognised, not coerced: nothing was lost.
    assert analysis.coerced_fields == []


def test_missing_labels_take_safe_defaults() -> None:
    """Urgency defaults to low, not high. An unknown urgency must not send
    somebody an immediate email at two in the morning."""
    analysis = parse_analysis({"relevant": True, "summary": "Something happened."})
    assert analysis.urgency == Urgency.LOW
    assert analysis.topic == Topic.OTHER
    assert analysis.event_type == EventType.OTHER
    assert analysis.sentiment == Sentiment.NEUTRAL


# -- numbers: unforgiving ----------------------------------------------------


def test_a_number_wrapped_in_currency_is_read() -> None:
    analysis = parse_analysis(
        {**GOOD_PAYLOAD, "facts": [{**GOOD_PAYLOAD["facts"][0], "magnitude": "Rs 9.5"}]}
    )
    assert analysis.facts[0].magnitude == Decimal("9.5")


def test_a_number_with_thousands_separators_is_read() -> None:
    analysis = parse_analysis(
        {**GOOD_PAYLOAD, "facts": [{**GOOD_PAYLOAD["facts"][0], "new_value": "1,234.50"}]}
    )
    assert analysis.facts[0].new_value == Decimal("1234.50")


def test_a_word_where_a_number_belongs_becomes_null_not_a_guess() -> None:
    """"about ten" is not a number. Null means we cannot estimate, and the
    product says so -- which is the honest outcome."""
    analysis = parse_analysis(
        {**GOOD_PAYLOAD, "facts": [{**GOOD_PAYLOAD["facts"][0], "magnitude": "double"}]}
    )
    assert analysis.facts[0].magnitude is None


def test_a_date_that_is_not_a_date_becomes_null() -> None:
    """Models answer "immediately" here regularly, and the column is a date."""
    analysis = parse_analysis(
        {
            **GOOD_PAYLOAD,
            "facts": [{**GOOD_PAYLOAD["facts"][0], "effective_date": "immediately"}],
        }
    )
    assert analysis.facts[0].effective_date is None


def test_a_fact_with_nothing_in_it_is_discarded() -> None:
    analysis = parse_analysis(
        {**GOOD_PAYLOAD, "facts": [{"commodity": "petrol", "evidence": "Prices moved."}]}
    )
    assert analysis.facts == []


# -- shape: forgiving --------------------------------------------------------


def test_a_comma_separated_string_is_accepted_where_a_list_was_asked_for() -> None:
    analysis = parse_analysis({**GOOD_PAYLOAD, "industries": "construction, cement, steel"})
    assert analysis.industries == ["construction", "cement", "steel"]


def test_plain_city_names_are_accepted() -> None:
    analysis = parse_analysis({**GOOD_PAYLOAD, "cities": ["Lahore", "Multan"]})
    assert [c.city for c in analysis.cities] == ["Lahore", "Multan"]
    assert analysis.cities[0].province is None


def test_placeholder_entries_are_stripped() -> None:
    """Models fill empty lists with "None" and "N/A" rather than leaving them
    empty, and a watchlist matching on a company called "N/A" is a bug."""
    analysis = parse_analysis({**GOOD_PAYLOAD, "companies": ["None", "N/A", "Lucky Cement"]})
    assert analysis.companies == ["Lucky Cement"]


def test_garbage_in_a_list_field_is_ignored_not_fatal() -> None:
    analysis = parse_analysis({**GOOD_PAYLOAD, "companies": 42, "facts": "none"})
    assert analysis.companies == []
    assert analysis.facts == []


# -- limits ------------------------------------------------------------------


def test_a_runaway_summary_is_truncated() -> None:
    """Also a legal boundary: our summary must not grow into a reproduction
    of the publisher's article."""
    analysis = parse_analysis({**GOOD_PAYLOAD, "summary": "word " * 500})
    assert len(analysis.summary) <= MAX_SUMMARY_CHARS


def test_too_many_facts_are_capped() -> None:
    fact = GOOD_PAYLOAD["facts"][0]
    analysis = parse_analysis({**GOOD_PAYLOAD, "facts": [fact] * 40})
    assert len(analysis.facts) <= MAX_FACTS


def test_forty_company_names_do_not_all_reach_the_database() -> None:
    analysis = parse_analysis({**GOOD_PAYLOAD, "companies": [f"Company {i}" for i in range(40)]})
    assert len(analysis.companies) <= 12


def test_one_name_per_commodity_whatever_the_model_called_it() -> None:
    """The model wrote "high-speed diesel" in one article and "diesel" in
    the next, and every page that draws a series keyed on the string, so
    each spelling became a line with one reading and nothing to compare."""
    from app.analysis.schema import canonical_commodity

    assert canonical_commodity("High-Speed Diesel") == "diesel"
    assert canonical_commodity("HSD") == "diesel"
    assert canonical_commodity("Petrol (motor spirit)") == "petrol"
    assert canonical_commodity("PKR/USD") == "usd_pkr"
    assert canonical_commodity("US dollar") == "usd_pkr"
    assert canonical_commodity("cotton yarn") == "yarn"
    assert canonical_commodity("lint cotton") == "cotton"
    assert canonical_commodity("steel rebar") == "steel_rebar", "unknown names are kept"
    assert canonical_commodity("  ") is None
    assert canonical_commodity(None) is None


def test_a_long_reply_in_a_short_text_field_is_cut_rather_than_refused() -> None:
    """A `max_length` on its own rejects. "PKR per 50kg bag, ex-factory
    Karachi, inclusive of sales tax" in the unit field raised
    ValidationError, and three such replies in a row left the article
    FAILED over a column width. The text was fine; its length was not."""
    from app.analysis.schema import (
        MAX_CITY_CHARS,
        MAX_PROVINCE_CHARS,
        MAX_REASON_CHARS,
        MAX_UNIT_CHARS,
    )

    analysis = parse_analysis(
        {
            **GOOD_PAYLOAD,
            "irrelevant_reason": "  " + "not about business " * 30,
            "cities": [{"city": "Karachi " * 40, "province": "Sindh " * 20}],
            "facts": [{**GOOD_PAYLOAD["facts"][0], "unit": "PKR per 50kg bag " * 5}],
        }
    )

    assert len(analysis.irrelevant_reason) <= MAX_REASON_CHARS
    assert analysis.irrelevant_reason.startswith("not about business")
    assert len(analysis.cities[0].city) <= MAX_CITY_CHARS
    assert len(analysis.cities[0].province) <= MAX_PROVINCE_CHARS
    assert len(analysis.facts[0].unit) <= MAX_UNIT_CHARS
    assert analysis.facts[0].unit.startswith("PKR per 50kg bag")


def test_a_non_text_value_in_a_text_field_becomes_null() -> None:
    analysis = parse_analysis(
        {
            **GOOD_PAYLOAD,
            "irrelevant_reason": 42,
            "cities": [{"city": "Karachi", "province": ["Sindh"]}, {"city": 7}],
            "facts": [{**GOOD_PAYLOAD["facts"][0], "unit": {"per": "litre"}}],
        }
    )
    assert analysis.irrelevant_reason is None
    assert [c.city for c in analysis.cities] == ["Karachi"]
    assert analysis.cities[0].province is None
    assert analysis.facts[0].unit is None


# -- the empty case ----------------------------------------------------------


def test_an_empty_object_parses_to_a_safe_irrelevant_analysis() -> None:
    """A model that returns {} must not produce an article that is relevant,
    urgent and about nothing."""
    analysis = ArticleAnalysis.model_validate({})
    assert analysis.relevant is False
    assert analysis.pakistan_relevant is False
    assert analysis.urgency == Urgency.LOW
    assert analysis.summary is None

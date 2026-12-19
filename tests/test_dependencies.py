"""What a business depends on, and the prices behind each one.

Three things are worth testing here.

**The list is complete and legible.** A Lahore construction company was shown
cement and diesel, not because its dependency list was short but because the
panel rendered only what we held a price for. The list and the prices are
separate questions now, and the list is the longer of the two.

**Matching is on whole words.** The first version scored aliases by length
with a raw substring test, which sent every cement price to steel --
"reinfor*cement* bar" contains "cement", and seventeen characters beat six.
That is the second time this shape of bug has shipped, so it has a test.

**Nothing is drawn that was not measured.** A dependency with no observations
returns an empty series, and the interface says so rather than drawing a line.
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.business import catalogue
from app.business.catalogue import MATERIAL, OPERATIONAL


# -- the catalogue -----------------------------------------------------------


def test_construction_carries_every_dependency_the_brief_names() -> None:
    """The brief lists them explicitly. A builder's list is long because
    building is a trade with a long list, and showing two of them was the
    complaint that started this."""
    labels = " ".join(item.label.lower() for item in catalogue.for_industry("construction"))

    for expected in (
        "cement", "steel", "sand", "crush", "bricks", "ready-mix", "timber",
        "glass", "aluminium", "tiles", "paint", "waterproofing", "roofing",
        "electrical", "plumbing", "sanitary", "hvac", "insulation",
        "labour", "machinery", "diesel", "transport", "electricity",
        "water", "imported", "taxes",
    ):
        assert expected in labels, f"{expected} is missing from the construction list"


def test_a_construction_list_is_long_enough_to_be_useful() -> None:
    rows = catalogue.for_industry("construction")
    assert len(rows) >= 25, f"only {len(rows)} dependencies"
    assert sum(1 for item in rows if item.category == MATERIAL) >= 15
    assert sum(1 for item in rows if item.category == OPERATIONAL) >= 8


def test_materials_come_before_running_costs() -> None:
    """A reader scanning for what they buy should not step over electricity
    to find cement."""
    rows = catalogue.for_industry("construction")
    first_operational = next(
        index for index, item in enumerate(rows) if item.category == OPERATIONAL
    )
    assert all(item.category == MATERIAL for item in rows[:first_operational])


@pytest.mark.parametrize("industry", sorted(catalogue.BY_INDUSTRY))
def test_every_industry_has_a_detailed_list(industry: str) -> None:
    """The brief asks for the same treatment across industries, not just the
    one that was complained about. Even "other" gets the universal costs --
    everybody buys fuel, power and labour."""
    rows = catalogue.for_industry(industry)
    assert len(rows) >= 8, f"{industry} has only {len(rows)}"


@pytest.mark.parametrize(
    "industry",
    ["construction", "manufacturing", "textile", "retail", "food_agriculture",
     "energy", "healthcare"],
)
def test_an_industry_that_buys_things_lists_what_it_buys(industry: str) -> None:
    """Trade and finance are excluded: an importer's costs are freight and
    duty, and listing a material there would be us inventing one."""
    rows = catalogue.for_industry(industry)
    assert sum(1 for item in rows if item.category == MATERIAL) >= 4, industry


def test_every_dependency_states_what_a_price_in_it_would_mean() -> None:
    """Shown even where we hold nothing, so an empty detail view still says
    "PKR per bag" rather than leaving a reader guessing."""
    missing = [
        item.slug
        for item in catalogue.ALL.values()
        if item.category == MATERIAL and not item.unit
    ]
    assert not missing, f"no unit stated for: {missing}"


# -- matching ----------------------------------------------------------------


def test_cement_does_not_match_reinforcement() -> None:
    """The bug this file exists for. "reinforcement bar" contains "cement",
    and length-scored substring matching sent every cement price to steel."""
    assert catalogue.match_fact("cement").slug == "cement"
    assert catalogue.match_fact("cement bag").slug == "cement"
    assert catalogue.match_fact("reinforcement bar").slug == "steel"


def test_an_exact_name_always_wins() -> None:
    """Whatever longer alias might also match."""
    for name in ("cement", "steel", "diesel", "sand", "glass", "copper"):
        assert catalogue.match_fact(name).slug == name, name


def test_the_words_a_pakistani_paper_uses_are_matched() -> None:
    assert catalogue.match_fact("sariya").slug == "steel"
    assert catalogue.match_fact("Margalla crush").slug == "aggregate"
    assert catalogue.match_fact("high speed diesel").slug == "diesel"
    # Phutti is cotton as it leaves the field, priced on its own.
    assert catalogue.match_fact("phutti").slug == "seed_cotton"
    assert catalogue.match_fact("lint").slug == "cotton"


def test_an_unrelated_phrase_matches_nothing() -> None:
    """A story about capital gains tax is not news about an input."""
    for phrase in ("capital gains tax", "election results", "cricket series"):
        assert catalogue.match_fact(phrase) is None, phrase


def test_matching_copes_with_nothing() -> None:
    assert catalogue.match_fact(None) is None
    assert catalogue.match_fact("") is None
    assert catalogue.match_fact("   ") is None


def test_a_short_fact_name_is_not_found_inside_a_longer_dependency() -> None:
    """The same bug by the other door. `mentions_commodity` matched a short
    *dependency* on whole words but still let a short *fact name* match as a
    substring of a longer dependency -- so a fact the model called "tile"
    reached a retailer through "textiles". Short terms are whole words in
    both directions; a long one keeps the loose match that lets "diesel" find
    "high speed diesel"."""
    from app.business.industries import Dependencies, industry_by_slug

    dependencies = Dependencies(
        industry=industry_by_slug("retail"),
        commodities=frozenset({"textiles", "gasoline", "high speed diesel", "furnace oil"}),
        labels=frozenset(),
    )

    assert dependencies.mentions_commodity("tile") is None
    assert dependencies.mentions_commodity("gas") is None
    assert dependencies.mentions_commodity("diesel") == "high speed diesel"
    # A whole word is still a mention: a story about oil does concern
    # somebody who burns furnace oil.
    assert dependencies.mentions_commodity("oil") == "furnace oil"


# -- the price series --------------------------------------------------------


def test_the_ranges_the_brief_asks_for_are_offered() -> None:
    from app.business.dependencies import RANGES

    assert set(RANGES) == {"7d", "30d", "3m", "6m", "1y"}


def _history(points):
    from app.business.dependencies import History, Observation

    return History(
        slug="cement", label="Cement", unit="PKR per bag",
        points=[Observation(date=d, value=v) for d, v in points],
    )


def test_change_is_between_the_last_two_recorded_prices() -> None:
    """Not across the window. A reader asking what cement did means the last
    move; a window figure would compare against whatever fell at its edge."""
    history = _history([
        (dt.date(2026, 10, 1), 1000.0),
        (dt.date(2026, 11, 1), 1180.0),
        (dt.date(2026, 12, 1), 1210.0),
    ])
    assert history.change == pytest.approx((1210 - 1180) / 1180)
    assert history.window_change == pytest.approx((1210 - 1000) / 1000)
    assert history.direction == "up"


def test_a_single_observation_has_no_change_and_is_not_plottable() -> None:
    """One figure is a dot. Drawing it as a flat line asserts a stability the
    data does not show."""
    history = _history([(dt.date(2026, 12, 1), 1210.0)])
    assert history.has_data
    assert not history.plottable
    assert history.change is None
    assert history.direction == "unchanged"


def test_no_observations_is_an_answer_rather_than_an_error() -> None:
    history = _history([])
    assert not history.has_data
    assert not history.plottable
    assert history.latest is None
    assert history.change is None


def test_a_word_that_names_two_things_reaches_both() -> None:
    """LNG is a fuel to a haulier and a product to a power plant. Picking one
    winner would mean the other reader saw "no observations yet" over a price
    we hold. They do not share a list, so both can have it."""
    assert {d.slug for d in catalogue.match_all("lng")} >= {"lng", "cng"}
    assert {d.slug for d in catalogue.match_all("copper wire")} == {"copper", "electrical"}


def test_every_alias_reaches_the_entry_that_declares_it() -> None:
    """The guard against a new alias being quietly shadowed by an older,
    shorter one in another industry's list."""
    unreachable = [
        (slug, term)
        for slug, item in catalogue.ALL.items()
        for term in item.match_terms
        if slug not in {hit.slug for hit in catalogue.match_all(term)}
    ]
    assert not unreachable, unreachable


def test_a_tie_does_not_drag_in_a_weaker_match() -> None:
    """Ties are returned together only at the same strength. An exact match
    still excludes everything merely overlapping."""
    assert [d.slug for d in catalogue.match_all("cement")] == ["cement"]
    assert [d.slug for d in catalogue.match_all("sariya")] == ["steel"]


# -- which reading of a day wins --------------------------------------------


class _Rows:
    """A session that hands back prepared (fact, article) pairs.

    Enough to exercise the grouping in `history`, which is where the real
    bugs were. The SQL itself is compiled in test_sql.
    """

    def __init__(self, pairs):
        self.pairs = pairs
        self.statements = []

    def execute(self, statement, *args, **kwargs):
        from sqlalchemy.dialects import postgresql

        self.statements.append(str(statement.compile(dialect=postgresql.dialect())))
        return self

    def all(self):
        return self.pairs


def _pair(commodity, value, *, day, published, effective=None, previous=None,
          article_id=1, evidence=""):
    from app.models.content import Article, ExtractedFact

    fact = ExtractedFact(
        article_id=article_id, commodity=commodity, new_value=value,
        previous_value=previous, unit="PKR_per_litre",
        effective_date=dt.date(*effective) if effective else None,
        evidence=evidence,
    )
    article = Article(
        id=article_id, url=f"https://example.test/{article_id}", title="",
        published_at=dt.datetime(*published, tzinfo=dt.UTC),
    )
    article.source = None
    del day
    return fact, article


def test_a_day_keeps_the_figure_more_articles_printed() -> None:
    """Several outlets reporting one revision is one price, not three points,
    and agreement between them is the strongest signal we have."""
    from app.business.dependencies import history

    db = _Rows([
        _pair("petrol", 313.0, day=5, published=(2026, 12, 5, 9), effective=(2026, 12, 5), article_id=1),
        _pair("petrol", 313.0, day=5, published=(2026, 12, 5, 10), effective=(2026, 12, 5), article_id=2),
        _pair("petrol", 999.0, day=5, published=(2026, 12, 5, 23), article_id=3),
    ])
    out = history(db, "petrol", "30d")

    assert len(out.points) == 1
    assert out.points[0].value == 313.0
    assert out.points[0].corroborations == 2


def test_a_figure_that_merely_shares_the_unit_does_not_displace_the_price() -> None:
    """The bug this rule exists for. A story about the petrol price
    *differential* rising to Rs55 was published after the story giving the
    pump price as Rs311 on the same day, overwrote it, and turned the next
    day into a 469% rise."""
    from app.business.dependencies import history

    db = _Rows([
        _pair("petrol", 311.0, day=4, published=(2026, 12, 4, 8),
              effective=(2026, 12, 4), previous=312.0, article_id=52),
        _pair("petrol", 55.0, day=4, published=(2026, 12, 4, 20),
              previous=49.02, article_id=88,
              evidence="The differential initially stood at Rs49.02 per litre."),
        _pair("petrol", 313.0, day=5, published=(2026, 12, 5, 9),
              effective=(2026, 12, 5), article_id=114),
    ])
    out = history(db, "petrol", "30d")

    assert [point.value for point in out.points] == [311.0, 313.0]
    assert out.change == pytest.approx((313 - 311) / 311)
    assert out.direction == "up"


def test_demo_rows_are_excluded_from_every_price_series() -> None:
    """`seed-demo` writes obviously fake figures so the interface can be
    looked at before a collection run. An invented point looks exactly like a
    real one on a chart, which is the failure this module exists to avoid.

    Asserted on the SQL because that is where the exclusion lives.
    """
    from app.business.dependencies import history
    from app.sources import DEMO_MARKER

    db = _Rows([])
    history(db, "cement", "1y")

    assert db.statements, "no query was built"
    for statement in db.statements:
        assert "NOT LIKE" in statement.upper(), statement
    assert DEMO_MARKER == "demo.marketgrind.invalid"


def test_the_count_on_a_card_is_the_number_of_points_the_chart_will_draw() -> None:
    """Counted in days, not in articles. Three outlets reporting one revision
    is one point, and a card promising four readings that opens on a two-point
    line is a card that lied.

    The grid and the chart are built from the same `_series` call, so there is
    one definition of a point rather than two that can drift apart.
    """
    from app.business.dependencies import _series

    db = _Rows([
        _pair("petrol", 313.0, day=5, published=(2026, 12, 5, 9), effective=(2026, 12, 5), article_id=1),
        _pair("petrol", 313.0, day=5, published=(2026, 12, 5, 10), effective=(2026, 12, 5), article_id=2),
        _pair("petrol", 313.0, day=5, published=(2026, 12, 5, 11), effective=(2026, 12, 5), article_id=3),
        _pair("petrol", 311.0, day=4, published=(2026, 12, 4, 9), effective=(2026, 12, 4), article_id=4),
    ])

    series = _series(db, "30d")
    assert len(series["petrol"]) == 2
    assert series["petrol"][-1].corroborations == 3


def test_one_query_serves_the_whole_grid() -> None:
    """A construction profile has thirty-one dependencies. Building a series
    per row would be thirty-one round trips to draw one screen, which is how
    a page gets slow without anybody noticing."""
    from app.business.dependencies import _series

    db = _Rows([
        _pair("cement", 1210.0, day=5, published=(2026, 12, 5, 9), article_id=1),
        _pair("diesel", 341.0, day=5, published=(2026, 12, 5, 9), article_id=2),
        _pair("petrol", 313.0, day=5, published=(2026, 12, 5, 9), article_id=3),
    ])

    series = _series(db, "30d")
    assert len(db.statements) == 1, f"{len(db.statements)} queries for one grid"
    assert set(series) >= {"cement", "diesel", "petrol"}


def test_each_market_gets_its_own_currency_in_the_units() -> None:
    """A Saudi or British business must not be shown rupee units."""
    for code, currency in (("SA", "SAR"), ("GB", "GBP"), ("KE", "KES"), ("BD", "BDT")):
        units = [item.unit for item in catalogue.for_industry("logistics", code)]
        assert not any("PKR" in unit for unit in units), code
        assert any(unit.startswith(currency) for unit in units), code
    assert catalogue.for_industry("logistics", "PK") == catalogue.for_industry("logistics")


def test_market_measures_and_names_follow_the_market() -> None:
    us = {item.slug: item for item in catalogue.for_industry("logistics", "US")}
    assert us["petrol"].label == "Gasoline" and us["petrol"].unit == "USD per gallon"
    assert "usd_pkr" not in us, "an American business has no dollar exchange-rate cost"
    assert "fed" not in us["taxes"].aliases, "FED is Pakistan's excise duty, not the US central bank"
    uk = {item.slug: item for item in catalogue.for_industry("logistics", "GB")}
    assert uk["electricity"].unit == "GBP per kWh" and "bank rate" in uk["policy_rate"].aliases
    assert "kibor" not in uk["policy_rate"].aliases

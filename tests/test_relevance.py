"""Does a business actually get *its own* news?

This is the test file for the product's central claim. Before it existed,
`business_profiles.industry` was collected at registration and read in one
place -- picking an impact coefficient -- and `article_industries` was written
by the model on every article and read by nothing. Two businesses in different
trades who had ticked the same topics received byte-identical feeds.

So the assertions here are mostly of the form "these two businesses must NOT
see the same thing". A test that only checks a builder sees cement news would
have passed throughout the period when everybody saw cement news.

The brief names five businesses to verify. They are the fixtures below, and
every one of them is checked: construction, logistics, manufacturing, retail,
and a startup that answered almost nothing.
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.alerts.matching import UserInterests, reason_for
from app.business.industries import (
    INDUSTRIES,
    dependencies_for,
    industry_by_slug,
    label_for,
)
from app.models.content import Article
from app.models.enums import (
    AnalysisStatus,
    BusinessSize,
    BusinessType,
    Language,
    MatchReason,
    RevenueRange,
    Topic,
    TranslationStatus,
    Urgency,
)
from app.models.user import BusinessProfile

NOW = dt.datetime.now(dt.UTC)


# -- the five businesses the brief asks for ----------------------------------


def profile_for(slug: str, **overrides) -> BusinessProfile:
    defaults = dict(
        id=1, user_id=1, industry=slug, size=BusinessSize.SMALL,
        business_type=BusinessType.SMALL,
        revenue_range=RevenueRange.R5M_25M, onboarding_completed_at=NOW,
    )
    defaults.update(overrides)
    return BusinessProfile(**defaults)


BUSINESSES = {
    "construction": profile_for(
        "construction",
        description="We cast precast concrete panels for housing schemes.",
        main_materials="Cement, steel rebar, sand.",
        primary_city="Lahore",
    ),
    "logistics": profile_for(
        "logistics",
        description="We run thirty prime movers between Karachi and Lahore.",
        main_materials="Diesel, tyres.",
        primary_city="Karachi",
    ),
    "manufacturing": profile_for(
        "manufacturing",
        description="We injection-mould plastic housings for appliances.",
        main_materials="Polymer, resin, electricity.",
        primary_city="Faisalabad",
    ),
    "retail": profile_for(
        "retail",
        description="Two electronics shops and an online storefront.",
        main_materials="Electronics, appliances.",
        primary_city="Islamabad",
    ),
    "real_estate": profile_for(
        "real_estate",
        description="We broker plots and apartments and build the occasional block.",
        main_materials="Land, cement, finishing materials.",
        primary_city="Lahore",
    ),
    "automotive": profile_for(
        "automotive",
        description="A used-car showroom and an online listings page.",
        main_materials="Vehicles, tyres, spare parts.",
        primary_city="Karachi",
    ),
    "furniture": profile_for(
        "furniture",
        description="We make sofas and office furniture to order.",
        main_materials="Timber, plywood, foam, fabric.",
        primary_city="Gujrat",
    ),
    # The brief's fifth case: a startup that skipped nearly everything.
    "startup": profile_for(
        "technology", business_type=BusinessType.STARTUP,
        revenue_range=RevenueRange.UNDISCLOSED,
        main_materials=None, main_products=None, description=None,
    ),
}


def interests_for(key: str, topics: set[str] | None = None) -> UserInterests:
    """A user who has ticked whatever topics are passed, and nothing else.

    Topics default to the same two for every business, which is the point: if
    the feed still differs, it differs because of the trade rather than
    because of what they ticked.
    """
    profile = BUSINESSES[key]
    item = UserInterests(user_id=1)
    item.topics = topics if topics is not None else {"commodity_prices", "fuel"}
    item.dependencies = dependencies_for(profile)
    return item


def make_article(title: str = "Cement prices rise", topic: Topic = Topic.COMMODITY_PRICES):
    article = Article(
        id=1, source_id=1, url="https://example.invalid/a", url_canonical="x",
        url_hash="h", title=title, title_key="k", published_at=NOW, fetched_at=NOW,
        original_language=Language.ENGLISH,
        translation_status=TranslationStatus.NOT_NEEDED,
        analysis_status=AnalysisStatus.DONE, analysis_attempts=1,
        relevant=True, topic=topic, urgency=Urgency.MEDIUM,
    )
    return article


def match(key, article, companies=None, cities=None, commodities=None, labels=None,
          topics=None):
    return reason_for(
        article, interests_for(key, topics),
        companies or set(), cities or set(),
        commodities or set(), labels or set(),
    )


# -- the bug this package exists to fix --------------------------------------


def test_two_trades_with_identical_topics_do_not_get_identical_feeds() -> None:
    """The regression that matters. Both have ticked commodity prices; only
    one of them buys cement."""
    article = make_article("Cement prices up Rs30 a bag")

    builder = match("construction", article, commodities={"cement"}, labels={"construction"})
    haulier = match("logistics", article, commodities={"cement"}, labels={"construction"})

    assert builder is not None
    assert builder[0] == MatchReason.DEPENDENCY
    assert builder[1] == "cement"

    # The haulier does not match at all, which reverses how this test used to
    # read. It asserted that they still matched on the weakest reason, on the
    # argument that they *had* ticked commodity prices and a weak reason
    # ranks the article down the feed rather than leading with it.
    #
    # In a real account that argument did not survive contact: the feed of a
    # six-van courier carried a cement price rise and five weekly price-index
    # reports, none of which they could act on. Ranked last is still in the
    # feed, and a feed carrying things a reader cannot use is one they stop
    # reading.
    #
    # The trade is real and worth stating: a haulier who hauls cement now
    # sees nothing about cement until they add it to what they buy. That is
    # the same answer this product gives everywhere else, and it is a claim
    # about their business rather than about a category.
    assert haulier is None


def test_a_software_house_is_not_shown_cement() -> None:
    """The brief's rule, stated plainly: never show construction data to a
    company that has nothing to do with construction."""
    article = make_article("Cement prices up Rs30 a bag")
    assert match("startup", article, commodities={"cement"}, labels={"construction"},
                 topics=set()) is None


def test_a_haulier_is_shown_diesel_without_having_ticked_anything() -> None:
    """Somebody who told us they run lorries has already said what matters to
    them. Requiring them to tick "fuel" as well is the form asking twice."""
    article = make_article("Diesel up Rs2 a litre", Topic.FUEL)
    outcome = match("logistics", article, commodities={"diesel"}, topics=set())

    assert outcome is not None
    assert outcome[0] == MatchReason.DEPENDENCY
    assert outcome[1] == "diesel"


@pytest.mark.parametrize(
    "key,commodity",
    [
        ("construction", "cement"),
        ("logistics", "diesel"),
        ("manufacturing", "polymer"),
        ("retail", "electronics"),
        ("real_estate", "land"),
        ("automotive", "tyres"),
        ("furniture", "plywood"),
    ],
)
def test_each_trade_is_matched_on_what_it_actually_buys(key: str, commodity: str) -> None:
    article = make_article(f"{commodity} prices move")
    outcome = match(key, article, commodities={commodity}, topics=set())
    assert outcome is not None, f"{key} was not matched on {commodity}"
    assert outcome[0] == MatchReason.DEPENDENCY


@pytest.mark.parametrize(
    "key,foreign",
    [
        ("construction", "polymer"),
        ("logistics", "cement"),
        ("retail", "fertiliser"),
        ("manufacturing", "wheat"),
        # A vehicle dealer is not a builder, an estate agent does not buy
        # polymer, and a furniture maker does not buy fertiliser. Splitting
        # these three out of "other" is worth nothing if they then match
        # everything.
        ("automotive", "cement"),
        ("real_estate", "polymer"),
        ("furniture", "fertiliser"),
    ],
)
def test_no_trade_is_matched_on_what_it_does_not_buy(key: str, foreign: str) -> None:
    """The other half, and the half that was broken."""
    article = make_article(f"{foreign} prices move")
    assert match(key, article, commodities={foreign}, topics=set()) is None


# -- the reasons, in the order they explain themselves -----------------------


def test_a_company_the_reader_tracks_beats_every_other_reason() -> None:
    """"You track Lucky Cement" is unanswerable; nothing explains better."""
    item = interests_for("construction")
    item.companies = {"lucky cement": "Lucky Cement"}
    outcome = reason_for(
        make_article(), item, {"lucky cement"}, {"lahore"}, {"cement"}, {"construction"}
    )
    assert outcome == (MatchReason.COMPANY, "Lucky Cement")


def test_a_dependency_beats_the_topic_that_also_matched() -> None:
    """"Cement, which you buy" tells the reader more than "you follow
    commodity prices", so it is the one shown."""
    outcome = match("construction", make_article(), commodities={"cement"})
    assert outcome[0] == MatchReason.DEPENDENCY


def test_the_industry_label_matches_when_no_commodity_does() -> None:
    """A sector story with no price in it -- "construction slows in Punjab" --
    still belongs to a builder."""
    article = make_article("Construction activity slows across Punjab", Topic.OTHER)
    outcome = match("construction", article, labels={"construction"}, topics=set())
    assert outcome == (MatchReason.INDUSTRY, "Construction and building materials")


def test_a_users_own_keyword_is_matched_on_the_headline() -> None:
    profile = profile_for("other", monitoring_keywords="gwadar, dry port")
    item = UserInterests(user_id=1)
    item.dependencies = dependencies_for(profile)
    article = make_article("New dry port approved near Quetta", Topic.OTHER)

    outcome = reason_for(article, item, set(), set(), set(), set())
    assert outcome == (MatchReason.KEYWORD, "dry port")


def test_a_keyword_buried_in_the_body_is_not_a_match() -> None:
    """Checked against the headline only. A term in paragraph nine is not what
    the piece is about, and matching on it is how a watchlist becomes noise."""
    profile = profile_for("other", monitoring_keywords="gwadar")
    item = UserInterests(user_id=1)
    item.dependencies = dependencies_for(profile)

    outcome = reason_for(make_article("Rupee closes flat"), item, set(), set(), set(), set())
    assert outcome is None


# -- the table itself --------------------------------------------------------


def test_every_industry_has_dependencies_and_topics() -> None:
    """An industry with neither would silently produce an empty feed for
    everybody who picked it."""
    for industry in INDUSTRIES:
        assert industry.topics, f"{industry.slug} has no topics"
        assert industry.label
        if industry.slug not in ("other", "financial_services"):
            assert industry.commodities, f"{industry.slug} depends on nothing"


def test_the_browsers_industry_list_matches_the_tables() -> None:
    """Two copies of the same list, in two languages.

    `web/lib/onboarding-schema.ts` has to offer the same options the Python
    table understands. A slug only there is a choice that produces an empty
    feed; a slug only here is an industry nobody can pick. Neither failure
    shows up anywhere else, because the browser is perfectly happy to post a
    slug the backend has never heard of.
    """
    import pathlib
    import re

    source = pathlib.Path("web/lib/onboarding-schema.ts").read_text(encoding="utf-8")
    block = re.search(r"INDUSTRIES = \[(.*?)\] as const;", source, re.DOTALL)
    assert block, "could not find the INDUSTRIES list in onboarding-schema.ts"

    in_browser = re.findall(
        r'\{\s*value:\s*"([^"]+)",\s*label:\s*"([^"]+)"\s*\}', block.group(1)
    )
    in_python = [(industry.slug, industry.label) for industry in INDUSTRIES]

    assert in_browser == in_python, (
        "web/lib/onboarding-schema.ts and app/business/industries.py disagree.\n"
        f"  browser: {in_browser}\n"
        f"  python:  {in_python}"
    )


def test_every_new_trade_knows_what_moves_its_costs() -> None:
    """The three industries split out of 'other'.

    Each was previously served by the fallback, which is fuel and the rupee
    and nothing else. The point of giving them their own row is that a
    policy-rate decision reaches a car dealer and an estate agent, where it
    reaches a builder only indirectly.
    """
    for slug in ("real_estate", "automotive", "furniture"):
        industry = industry_by_slug(slug)
        assert industry.slug == slug, f"{slug} is falling back to another row"
        assert industry.commodities, slug
        assert industry.topics, slug
        assert industry.article_labels, slug
        assert industry.questions, slug

    # Both trades sell on credit, so a rate decision moves their volume and
    # not merely their borrowing.
    for slug in ("real_estate", "automotive"):
        assert Topic.INTEREST_RATE_SBP in industry_by_slug(slug).topics, slug


def test_an_unknown_industry_falls_back_rather_than_raising() -> None:
    """Called while rendering a page. A profile naming an industry we have
    since renamed must not take the dashboard down with it."""
    assert industry_by_slug("tile manufacturing in hub").slug == "other"
    assert industry_by_slug(None).slug == "other"
    assert industry_by_slug("").slug == "other"


def test_a_users_own_words_survive_an_unknown_industry() -> None:
    """Somebody who typed their own trade should see their own trade, not
    "Other"."""
    assert label_for("ceramic tiles") == "ceramic tiles"
    assert label_for("logistics") == "Logistics and transportation"


def test_the_old_free_text_industry_names_still_resolve() -> None:
    """Profiles written before the taxonomy existed used these. They must not
    all collapse to the fallback and lose their dependencies."""
    assert industry_by_slug("transport").slug == "logistics"
    assert industry_by_slug("textile").slug == "textile"


def test_a_profile_that_answered_nothing_still_depends_on_something() -> None:
    """The brief's fifth business. A startup that skipped every optional box
    must still see fuel and the rupee, which reach every business here."""
    dependencies = dependencies_for(BUSINESSES["startup"])
    assert Topic.EXCHANGE_RATE in dependencies.topics
    assert dependencies.industry.slug == "technology"


def test_a_missing_profile_does_not_crash_the_matcher() -> None:
    dependencies = dependencies_for(None)
    assert dependencies.topics
    assert dependencies.mentions_commodity("cement") is None


def test_what_a_user_typed_is_added_to_the_industry_defaults() -> None:
    """Somebody who lists diesel has told us something extra about themselves,
    not corrected our reading of their trade."""
    profile = profile_for("retail", main_materials="Diesel, generators.")
    dependencies = dependencies_for(profile)
    assert dependencies.mentions_commodity("diesel") == "diesel"
    assert dependencies.mentions_commodity("electronics") == "electronics"


def test_commodity_matching_survives_the_models_wording() -> None:
    """The model writes "high speed diesel" where a user writes "diesel", and
    "palm oil" where a profile says "cooking oil". Substring either way round,
    because requiring the two to agree exactly would drop most real matches."""
    dependencies = dependencies_for(BUSINESSES["logistics"])
    assert dependencies.mentions_commodity("high speed diesel") == "diesel"
    assert dependencies.mentions_commodity("  DIESEL  ") == "diesel"
    assert dependencies.mentions_commodity("cement") is None
    assert dependencies.mentions_commodity(None) is None
    assert dependencies.mentions_commodity("") is None


def test_a_dependency_shown_to_the_reader_carries_no_stray_punctuation() -> None:
    """These values are shown verbatim: "it is about diesel., which you buy"
    is what a reader saw before this, because people end a list of materials
    with a full stop like human beings rather than like a form."""
    profile = profile_for("construction", main_materials="Cement, steel rebar, diesel.")
    dependencies = dependencies_for(profile)

    assert "diesel" in dependencies.commodities
    assert "diesel." not in dependencies.commodities
    assert dependencies.mentions_commodity("diesel") == "diesel"


# -- the overview does not pad itself ----------------------------------------


def test_one_commodity_gets_one_chart() -> None:
    """A single fuel revision arrives as "diesel", "high speed diesel" and
    "HSD". Charting three lines tells a reader they depend on three things
    when they depend on one."""
    from app.users.overview import canonical_commodity

    assert canonical_commodity("high speed diesel") == "diesel"
    assert canonical_commodity("HSD") == "diesel"
    assert canonical_commodity("High-Speed Diesel") == "diesel"
    assert canonical_commodity("usd_pkr") == "usd/pkr"
    assert canonical_commodity("cement") == "cement", "unknown names pass through"
    assert canonical_commodity(None) == ""


def test_a_short_dependency_does_not_match_inside_a_longer_word() -> None:
    """Healthcare listed "api" as a dependency, and a three-letter substring
    match made a story about *capital* gains tax look like news about active
    pharmaceutical ingredients. That is the kind of false positive that makes
    a reader stop trusting the whole feed.
    """
    from app.business.industries import Dependencies, industry_by_slug

    dependencies = Dependencies(
        industry=industry_by_slug("healthcare"),
        commodities=frozenset({"api", "gas", "cement"}),
        labels=frozenset(),
    )

    assert dependencies.mentions_commodity("capital gains tax") is None
    assert dependencies.mentions_commodity("rapid testing kits") is None
    assert dependencies.mentions_commodity("api prices rise") == "api"
    assert dependencies.mentions_commodity("gas tariff raised") == "gas"
    # Longer terms keep the loose match that makes the feature work at all.
    assert dependencies.mentions_commodity("high speed diesel") is None
    assert dependencies.mentions_commodity("cement bags") == "cement"


def test_healthcare_no_longer_depends_on_an_ambiguous_abbreviation() -> None:
    assert "api" not in industry_by_slug("healthcare").commodities
    assert "active pharmaceutical ingredient" in industry_by_slug("healthcare").commodities

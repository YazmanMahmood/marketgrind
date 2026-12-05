"""Tests for the keyword pre-filter.

The headlines here are real ones from the verification run, including the
entertainment items that The News and Daily Times put at the top of their
feeds. Those two are the whole reason this filter exists, so they belong in
its tests rather than invented examples that are easier to classify.
"""

from __future__ import annotations

import pytest

from app.analysis.prefilter import prefilter, topic_hints

# -- things that must get through -------------------------------------------

BUSINESS_HEADLINES = [
    "Govt raises petrol price by Rs2, reduces diesel rate by Re1 for Dec5",
    "Petrol up Rs2, diesel sees Re1 decline per litre",
    "SBP keeps policy rate unchanged at 11pc",
    "Rupee closes at 310.50 against dollar in interbank market",
    "FBR misses November revenue target by Rs45 billion",
    "Cement prices rise Rs30 per bag in Punjab",
    "NEPRA approves Rs1.15 per unit increase in power tariff",
    "Protesters block M-2 motorway near Sheikhupura, traffic diverted",
    "Karachi Port congestion delays container clearance by five days",
    "New Petrol Price in Pakistan for Weekend after Fresh Hike",
    "Freelancers to Get Easy Access to Property Investments",
]

# -- things that must not ----------------------------------------------------

NOT_BUSINESS_HEADLINES = [
    # The actual top items from the site-wide feeds verification found.
    "Charles Leclerc reveals Taylor Swift concert surprise for wife",
    "Jill Biden speaks out against White House doctor's negligence amid Joe's "
    "'shocking' cancer journey",
    "Babar Azam scores century as Pakistan beat England in second ODI",
    "Lollywood actress announces engagement in Instagram post",
    "Your horoscope for today: what the stars say about money",
]


@pytest.mark.parametrize("headline", BUSINESS_HEADLINES)
def test_business_news_gets_through(headline: str) -> None:
    result = prefilter(headline, tier="2")
    assert result.keep, f"wrongly dropped: {headline} ({result.reason})"


@pytest.mark.parametrize("headline", NOT_BUSINESS_HEADLINES)
def test_entertainment_and_sport_are_dropped(headline: str) -> None:
    result = prefilter(headline, tier="2")
    assert not result.keep, f"wrongly kept: {headline}"


def test_a_dropped_article_says_why() -> None:
    """The reason is stored on the article and shown in the admin portal. A
    filter that drops things silently is one nobody can tune."""
    result = prefilter("Babar Azam scores century in third ODI", tier="2")
    assert not result.keep
    assert "odi" in result.reason.lower()


def test_an_empty_headline_is_dropped() -> None:
    assert not prefilter("", tier="2").keep
    assert not prefilter("   ", tier="2").keep


# -- official sources --------------------------------------------------------


def test_a_regulator_gets_through_with_no_keywords_at_all() -> None:
    """Official notifications are often too terse to contain a keyword:
    'S.R.O. 1234(I)/2026' is the entire headline, and it may be the most
    important thing published that day."""
    result = prefilter("S.R.O. 1234(I)/2026", tier="1")
    assert result.keep
    assert result.reason == "official source"


def test_a_regulator_is_still_not_given_a_cricket_story() -> None:
    """Tier 1 skips the keyword requirement, not the drop list. Government
    sites do publish sports announcements."""
    assert not prefilter("National cricket team felicitated at PM House", tier="1").keep


def test_a_newspaper_does_not_get_the_same_benefit() -> None:
    assert not prefilter("S.R.O. 1234(I)/2026", tier="2").keep


# -- the body as a second chance --------------------------------------------


def test_an_uninformative_headline_is_rescued_by_the_body() -> None:
    result = prefilter(
        "S.R.O. 1234(I)/2026",
        body="OGRA has notified a revised petrol price of Rs253.50 per litre, "
        "effective from midnight tonight.",
        tier="2",
    )
    assert result.keep
    assert "body" in result.reason


def test_a_real_headline_with_no_signal_is_rescued_by_its_body() -> None:
    """TechJuice's "MCB Live App Users Report Outage and Helpline Issues"
    contains no business keyword at all -- the bank's name is an initialism
    and "outage" is too generic to list. The body carries the signal, which
    is exactly what the second pass is for."""
    headline = "MCB Live App Users Report Outage and Helpline Issues"
    assert not prefilter(headline, tier="5").keep
    assert prefilter(
        headline,
        body="Customers of MCB Bank reported being unable to transfer funds "
        "for several hours on Thursday.",
        tier="5",
    ).keep


def test_the_body_cannot_rescue_something_the_headline_ruled_out() -> None:
    """A film review that mentions the economy in passing is still a film
    review, and the headline is what the article is about."""
    result = prefilter(
        "New Lollywood movie breaks box office records",
        body="Analysts said the film's success reflects a recovering economy "
        "and rising consumer spending across the retail industry.",
        tier="2",
    )
    assert not result.keep


# -- Urdu --------------------------------------------------------------------


def test_an_urdu_business_headline_gets_through_before_translation() -> None:
    """The filter runs before translation on purpose. Paying to translate
    something we were going to drop is the cost we are trying to avoid."""
    result = prefilter(
        "حکومت کا اگلے 3 روز کیلئے پیٹرولیم مصنوعات کی نئی قیمتوں کا اعلان",
        tier="3",
    )
    assert result.keep


def test_an_urdu_entertainment_headline_is_dropped_before_translation() -> None:
    assert not prefilter("معروف اداکارہ کی نئی فلم کا ٹریلر جاری", tier="3").keep


# -- the hints ---------------------------------------------------------------


def test_the_matched_keywords_point_at_a_topic() -> None:
    """Used on the admin page to show why an article was kept, and never sent
    to the model -- it has to read the article, not our hints."""
    result = prefilter("OGRA raises petrol and diesel prices per litre", tier="2")
    assert result.keep
    assert "fuel" in topic_hints(result)


def test_word_boundaries_are_respected() -> None:
    """`gas` must not fire on `Vegas`, or the filter is worthless."""
    assert not prefilter("Pakistani singer performs in Las Vegas", tier="2").keep


# -- word boundaries, both ends ---------------------------------------------
#
# The first version of _compile applied its lookbehind to an ungrouped
# alternation, which in a regex binds to the first alternative only. Every
# word after the first matched anywhere at all, so `port` fired on
# "supporting" and "Report". These are the regression tests.

SHOULD_NOT_MATCH = [
    "Troop deployment in Saudi Arabia aimed at supporting kingdom's self-defence",
    "MCB Live App Users Report Outage and Helpline Issues",
    "Pakistani singer performs in Las Vegas",
    "Portfolio of the new minister announced by PM House",
]

SHOULD_STILL_MATCH = [
    "Imports of edible oil rise 12pc in November",
    "Customs seizes smuggled goods worth Rs2bn at Torkham",
    "Karachi Port congestion delays container clearance",
    "SECP issues new regulations for listed companies",
    "Protesters block M-2 motorway near Sheikhupura",
    "KSE-100 index gains 900 points",
    "Sui gas tariffs revised by OGRA",
    "Cement prices rise Rs30 per bag in Punjab",
]


@pytest.mark.parametrize("headline", SHOULD_NOT_MATCH)
def test_a_keyword_inside_a_longer_word_does_not_fire(headline: str) -> None:
    assert not prefilter(headline, tier="2").keep, f"spurious match: {headline}"


@pytest.mark.parametrize("headline", SHOULD_STILL_MATCH)
def test_inflections_and_stems_still_match(headline: str) -> None:
    """`import` has to find `imports`, and `smuggl*` has to find `smuggled`."""
    assert prefilter(headline, tier="2").keep, f"wrongly dropped: {headline}"

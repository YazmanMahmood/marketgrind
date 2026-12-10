"""The cities, areas and pick-lists onboarding offers (app/geo.py)."""

from __future__ import annotations

from app import countries, geo
from app.business.industries import INDUSTRIES


def test_every_launched_market_offers_cities_and_every_city_its_areas() -> None:
    payload = geo.payload()
    codes = [country["code"] for country in payload["countries"]]
    assert codes == [country.code for country in countries.launched_countries()]
    for country in payload["countries"]:
        assert country["cities"], f"{country['name']} offers no cities"
        assert all(city["name"] for city in country["cities"])
    # Every city offered has areas to pick from: the areas box is a dropdown
    # with nothing to type into, so a city without areas is a dead end.
    for country in payload["countries"]:
        for city in country["cities"]:
            assert city["areas"], f"{city['name']} has no areas"


def test_areas_are_found_whatever_the_case_and_never_for_an_unknown_city() -> None:
    assert geo.areas_for("karachi") == geo.areas_for("Karachi")
    assert "Korangi Industrial Area" in geo.areas_for("Karachi")
    assert geo.areas_for("Nooriabad") == ()
    assert geo.areas_for(None) == ()


def test_cities_follow_the_country_and_fall_back_to_pakistan() -> None:
    assert geo.cities_for("AE")[0] == "Dubai"
    assert geo.cities_for("XX") == geo.cities_for("PK"), "an unknown code reads as the default market"


def test_every_industry_with_sub_industries_exists() -> None:
    slugs = {industry.slug for industry in INDUSTRIES}
    for slug, options in geo.SUB_INDUSTRIES.items():
        assert slug in slugs, f"{slug} is not an industry"
        assert options and len(set(options)) == len(options)
    assert len(set(geo.CHALLENGES)) == len(geo.CHALLENGES)
    assert len(set(geo.CUSTOMER_TYPES)) == len(geo.CUSTOMER_TYPES)

"""The country registry, and the rule that stops it lying.

The point of `app/countries.py` is that a market is defined before
it is launched, so the schema and the API can carry a Gulf business today
while registration still offers Pakistan alone. The test that matters most
here is the one asserting those two facts cannot drift apart: a market is
launchable only when there are sources to fill its feed.
"""

from __future__ import annotations

import pytest
import yaml

from app import countries


def test_pakistan_is_the_only_launched_market():
    launched = countries.launched_countries()
    assert [country.code for country in launched] == ["PK"]


def test_the_gulf_markets_are_defined_but_not_offered():
    """Defined so the schema can carry them; not offered, so nobody signs up
    for a feed we cannot fill."""
    for code in ("SA", "AE", "QA"):
        country = countries.by_code(code)
        assert country.code == code
        assert country.currency and len(country.currency) == 3
        assert not country.launched
        assert not countries.is_launched(code)


def test_a_market_is_only_launched_once_it_has_sources():
    """The rule the module docstring states, enforced rather than asserted.

    A launched market with no source in config/sources.yaml would give a
    business a working profile, a working dependency list and a permanently
    empty feed. This test fails the moment somebody flips `launched` without
    doing the collection work, which is exactly when it should.
    """
    with open("config/sources.yaml", encoding="utf-8") as handle:
        config = yaml.safe_load(handle)

    domains = " ".join(
        (source.get("domain") or "") for source in config.get("sources", [])
    )

    for country in countries.launched_countries():
        suffix = f".{country.code.lower()}"
        assert suffix in domains, (
            f"{country.name} is marked launched but config/sources.yaml has no "
            f"{suffix} source. Add sources or set launched=False."
        )


def test_registration_offers_exactly_the_launched_markets():
    """The browser's country list is a second copy, in another language.

    A code offered there but not launched here signs somebody up for a feed
    we cannot fill -- and the API answers their own onboarding with a 422,
    which is a strange thing to do to a person who picked from the menu we
    handed them. A launched market missing from the list cannot be chosen
    at all.
    """
    import pathlib
    import re

    source = pathlib.Path("web/lib/onboarding-schema.ts").read_text(encoding="utf-8")
    block = re.search(r"COUNTRIES = \[(.*?)\] as const;", source, re.DOTALL)
    assert block, "could not find the COUNTRIES list in onboarding-schema.ts"

    offered = re.findall(
        r'\{\s*value:\s*"([^"]+)",\s*label:\s*"([^"]+)"\s*\}', block.group(1)
    )
    launched = [(c.code, c.name) for c in countries.launched_countries()]

    assert offered == launched, (
        "web/lib/onboarding-schema.ts offers different markets than "
        f"app/countries.py has launched.\n  browser: {offered}\n  python:  {launched}"
    )


def test_an_unknown_code_falls_back_rather_than_raising():
    """Rendering must not fail on a bad code; validation must still see it."""
    assert countries.by_code("ZZ").code == "PK"
    assert countries.by_code(None).code == "PK"
    assert countries.by_code("").code == "PK"
    assert not countries.is_known("ZZ")
    assert not countries.is_launched("ZZ")


def test_codes_are_matched_case_and_space_insensitively():
    assert countries.by_code(" pk ").code == "PK"
    assert countries.is_known("sa")
    assert countries.currency_for("ae") == "AED"


def test_currency_maps_back_to_its_market():
    assert countries.country_for_currency("PKR").code == "PK"
    assert countries.country_for_currency("SAR").code == "SA"
    assert countries.country_for_currency("EUR") is None
    assert countries.country_for_currency(None) is None


def test_codes_and_currencies_are_unique_and_well_formed():
    codes = [country.code for country in countries.COUNTRIES]
    currencies = [country.currency for country in countries.COUNTRIES]
    assert len(codes) == len(set(codes))
    assert len(currencies) == len(set(currencies))

    for country in countries.COUNTRIES:
        assert len(country.code) == 2 and country.code.isupper()
        assert len(country.currency) == 3 and country.currency.isupper()
        assert country.minor_units >= 0
        assert country.languages
        assert country.currency_symbol


def test_every_timezone_is_real():
    """A timezone the standard library does not know would fail at runtime,
    in the formatter, on somebody's dashboard."""
    from zoneinfo import ZoneInfo

    for country in countries.COUNTRIES:
        assert ZoneInfo(country.timezone) is not None


def test_the_defaults_agree_with_each_other():
    assert countries.DEFAULT_CURRENCY == countries.currency_for(
        countries.DEFAULT_COUNTRY
    )
    assert countries.is_known(countries.DEFAULT_COUNTRY)
    assert countries.is_launched(countries.DEFAULT_COUNTRY)


@pytest.mark.parametrize(
    "amount,code,expected",
    [
        (6200, "PK", "Rs 6,200"),
        (6200.4, "PK", "Rs 6,200"),
        (-3802, "PK", "Rs -3,802"),
        (1000000, "SA", "SR 1,000,000"),
        (500, "ZZ", "Rs 500"),
        (None, "PK", ""),
    ],
)
def test_money_is_written_the_way_its_market_writes_it(amount, code, expected):
    assert countries.format_money(amount, code) == expected


@pytest.mark.parametrize(
    "amount,currency,expected",
    [
        # Pakistan groups in lakh and crore.
        (12_000_000, "PKR", "Rs 1.2 crore"),
        (2_400_000_000, "PKR", "Rs 240 crore"),
        (380_000, "PKR", "Rs 3.8 lakh"),
        (6192.37, "PKR", "Rs 6,200"),
        (450, "PKR", "Rs 450"),
        # The Gulf does not. This is the whole point of the grouping field:
        # "SR 1.2 crore" would be a symbol swap that changed nothing.
        (12_000_000, "SAR", "SR 12m"),
        (2_400_000_000, "SAR", "SR 2.4bn"),
        (380_000, "SAR", "SR 380,000"),
        (6192.37, "AED", "AED 6,200"),
        (450, "QAR", "QR 450"),
        # A saving is a negative band, and the sign has to survive.
        (-3802, "PKR", "−Rs 3,800"),
        # Unknown and missing both degrade to the default rather than failing.
        (450, "EUR", "Rs 450"),
        (450, None, "Rs 450"),
        (None, "PKR", "—"),
    ],
)
def test_amounts_are_abbreviated_the_way_their_market_abbreviates(
    amount, currency, expected
):
    assert countries.abbreviate_money(amount, currency) == expected


def test_every_market_declares_a_grouping_we_can_format():
    """A new market with a typo in its grouping would silently format western.

    `abbreviate_money` branches on `south_asian` and treats everything else
    as western, which is the right default but the wrong thing to reach by
    accident.
    """
    for country in countries.COUNTRIES:
        assert country.grouping in {"south_asian", "western"}, (
            f"{country.name} has grouping {country.grouping!r}"
        )


def test_the_browser_writes_money_the_same_way_python_does():
    """`web/lib/markets.ts` is a second copy of this table in another language.

    The frontend formats amounts that never pass through a Jinja template, so
    it needs the rules locally. Two implementations of "how is money written"
    that disagree is how a dashboard shows one figure two ways on two pages.
    """
    import pathlib
    import re

    source = pathlib.Path("web/lib/markets.ts").read_text(encoding="utf-8")
    block = re.search(r"MARKETS: Record<string, Market> = \{(.*?)\n\};", source, re.DOTALL)
    assert block, "could not find the MARKETS table in markets.ts"

    offered = re.findall(
        r'\w+:\s*\{\s*currency:\s*"([^"]+)",\s*symbol:\s*"([^"]+)",\s*'
        r'grouping:\s*"([^"]+)"\s*\}',
        block.group(1),
    )
    python = [(c.currency, c.currency_symbol, c.grouping) for c in countries.COUNTRIES]

    assert offered == python, (
        "web/lib/markets.ts and app/countries.py disagree about how money is "
        f"written.\n  browser: {offered}\n  python:  {python}"
    )

    default = re.search(r'DEFAULT_CURRENCY = "([^"]+)"', source)
    assert default and default.group(1) == countries.DEFAULT_CURRENCY

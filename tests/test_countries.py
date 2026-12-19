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


def test_pakistan_and_the_six_gcc_markets_are_launched():
    launched = countries.launched_countries()
    assert [country.code for country in launched] == ["PK", "SA", "AE", "QA", "OM", "KW", "BH"]


def test_every_gulf_market_carries_its_own_currency_and_minor_units():
    """The dinars run to three decimal places; a formatter assuming two is
    wrong by a factor of ten, which is why the field exists."""
    for code, minor in (("SA", 2), ("AE", 2), ("QA", 2), ("OM", 3), ("KW", 3), ("BH", 3)):
        country = countries.by_code(code)
        assert country.code == code
        assert country.currency and len(country.currency) == 3
        assert country.minor_units == minor
        assert country.launched and countries.is_launched(code)


def test_a_market_is_only_launched_once_it_has_sources():
    """The rule the module docstring states, enforced rather than asserted.

    A launched market with no source in config/sources.yaml would give a
    business a working profile, a working dependency list and a permanently
    empty feed. This test fails the moment somebody flips `launched` without
    doing the collection work, which is exactly when it should.
    """
    with open("config/sources.yaml", encoding="utf-8") as handle:
        config = yaml.safe_load(handle)

    markets = {
        (source.get("country") or "PK").upper()
        for source in config.get("sources", [])
        if source.get("enabled")
    }

    for country in countries.launched_countries():
        assert country.code in markets, (
            f"{country.name} is marked launched but config/sources.yaml has no "
            f"enabled source with country: {country.code}. Add one or set launched=False."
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
    # The euro is shared; the first market defined for it is Ireland, so a
    # row with a currency and no country is written in English conventions.
    assert countries.country_for_currency("EUR").code == "IE"
    assert countries.country_for_currency("XXX") is None
    assert countries.country_for_currency(None) is None


def test_a_shared_currency_follows_the_business_country():
    """A German and an Irish business write the same euro differently, and
    a row that names both its currency and its country is written the
    country's way. A country whose currency is not the one asked for
    yields to the currency: a rupee estimate for a Dubai reader is still
    in rupees."""
    assert countries.market_for("EUR", "DE").code == "DE"
    assert countries.market_for("EUR", "IE").code == "IE"
    assert countries.market_for("EUR", None).code == "IE"
    assert countries.market_for("PKR", "AE").code == "PK"
    assert countries.market_for(None, "AE").code == "AE"


def test_codes_are_unique_and_shared_currencies_agree():
    """Codes are keys and must be unique. A currency may be shared -- the
    euro is -- but every market sharing it must agree on its symbol and
    its minor units, or the same amount would read two ways."""
    codes = [country.code for country in countries.COUNTRIES]
    assert len(codes) == len(set(codes))

    by_currency: dict[str, set[tuple[str, int]]] = {}
    for country in countries.COUNTRIES:
        assert len(country.code) == 2 and country.code.isupper()
        assert len(country.currency) == 3 and country.currency.isupper()
        assert country.minor_units >= 0
        assert country.languages
        assert country.currency_symbol
        assert country.date_order in {"dmy", "mdy"}
        assert "-" in country.locale or country.locale == "en"
        by_currency.setdefault(country.currency, set()).add(
            (country.currency_symbol, country.minor_units)
        )
    disagreeing = {cur: forms for cur, forms in by_currency.items() if len(forms) > 1}
    assert not disagreeing, disagreeing


def test_the_defined_markets_wait_for_their_sources():
    """Stage 1 defines the UK, Ireland, Australia, the US, Germany, France
    and the Netherlands so the formatters and the schema can carry them.
    None is launched until Stage 4 gives it sources."""
    for code in ("GB", "IE", "AU", "US", "DE", "FR", "NL", "BD", "KE"):
        assert countries.is_known(code)
        assert not countries.is_launched(code), f"{code} launched without sources"


def test_the_one_month_first_market_is_the_united_states():
    assert countries.by_code("US").date_order == "mdy"
    assert all(c.date_order == "dmy" for c in countries.COUNTRIES if c.code != "US")


def test_markets_spanning_zones_list_every_zone_with_the_default_first():
    from zoneinfo import ZoneInfo

    for country in countries.COUNTRIES:
        zones = country.all_timezones
        assert zones[0] == country.timezone
        for zone in zones:
            assert ZoneInfo(zone) is not None
    assert len(countries.by_code("US").all_timezones) > 1
    assert len(countries.by_code("AU").all_timezones) > 1
    assert countries.by_code("PK").all_timezones == ("Asia/Karachi",)


def test_gemini_unpaid_tier_is_refused_for_the_eea_switzerland_and_the_uk():
    """Google's terms (ai.google.dev/gemini-api/terms): the unpaid services
    may not be used for an application in the EEA, Switzerland or the UK.
    The router asks this; the set lists every EEA member, not only the
    markets this product has defined."""
    for code in ("GB", "IE", "DE", "FR", "NL", "CH", "NO", "IS", "PL", "ES"):
        assert not countries.gemini_free_tier_allowed(code), code
    for code in ("PK", "SA", "AE", "US", "AU", None, ""):
        assert countries.gemini_free_tier_allowed(code), code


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
        # The sign leads the whole figure, symbol included, as ICU writes it.
        (-3802, "PK", "-Rs 3,802"),
        (1000000, "SA", "SR 1,000,000"),
        (500, "ZZ", "Rs 500"),
        (None, "PK", ""),
        # Symbols that are not letters take no space; the locale decides the
        # side and the separators.
        (6200, "GB", "£6,200"),
        (6200, "US", "$6,200"),
        (6200, "DE", "6.200 €"),
        (6200, "FR", "6\u202f200 €"),
        (6200, "NL", "€ 6.200"),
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
        # A currency with no country takes its first market's conventions.
        (450, "EUR", "€450"),
        # Unknown and missing both degrade to the default rather than failing.
        (450, "XXX", "Rs 450"),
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
        r'\w+:\s*\{\s*country:\s*"([^"]+)",\s*currency:\s*"([^"]+)",\s*symbol:\s*"([^"]+)",\s*'
        r'minorUnits:\s*(\d+),\s*grouping:\s*"([^"]+)",\s*locale:\s*"([^"]+)",\s*'
        r'dateOrder:\s*"([^"]+)"\s*\}',
        block.group(1),
    )
    python = [
        (c.code, c.currency, c.currency_symbol, str(c.minor_units), c.grouping, c.locale, c.date_order)
        for c in countries.COUNTRIES
    ]

    assert offered == python, (
        "web/lib/markets.ts and app/countries.py disagree about how money is "
        f"written.\n  browser: {offered}\n  python:  {python}"
    )

    default = re.search(r'DEFAULT_CURRENCY = "([^"]+)"', source)
    assert default and default.group(1) == countries.DEFAULT_CURRENCY


# -- the literals that got past the formatters -------------------------------


def test_the_symbol_helper_exists_so_a_sentence_need_not_inline_one() -> None:
    """`abbreviate_money` owns the whole string, which is right where a figure
    stands alone and wrong inside a written sentence.

    "Diesel rose from Rs 272.5 to Rs 281.9" needs the paisa that rounding
    takes away, and a commodity price is not an estimate carrying a thirty
    per cent band. Without a symbol-only helper the only way to write that
    sentence is to inline "Rs" -- which is how seven of them survived the
    currency work.
    """
    assert countries.symbol_for("PKR") == "Rs"
    assert countries.symbol_for("SAR") == "SR"
    assert countries.symbol_for("QAR") == "QR"
    assert countries.symbol_for("EUR") == "€"
    # Same forgiving fallback as everything else on a render path.
    assert countries.symbol_for("XXX") == "Rs"
    assert countries.symbol_for(None) == "Rs"


def test_both_runtimes_write_money_from_the_same_fixture():
    """tests/fixtures/money.json is the contract between Babel here and
    `Intl.NumberFormat` in the browser (web/test/format.test.ts reads the
    same file). The strings are written by hand, so neither side is the
    other's oracle."""
    import json
    import pathlib

    cases = json.loads(
        pathlib.Path("tests/fixtures/money.json").read_text(encoding="utf-8")
    )["cases"]
    assert len(cases) >= 20
    for case in cases:
        if "estimate" in case:
            assert countries.abbreviate_money(case["amount"], case["currency"], case["country"]) == case["estimate"], case
        if "exact" in case:
            assert countries.format_price(case["amount"], case["currency"], case["country"]) == case["exact"], case


def test_no_live_string_in_the_application_hard_codes_a_currency_symbol() -> None:
    """The guard that stops this coming back.

    `a6a36b7` fixed the two formatters, and rupees were called the last PKR
    assumption standing. They were not: seven "Rs" literals were sitting
    inside explanation text and inside the assistant's prompt, where no
    formatter was ever called -- so nothing failed, and a business in Riyadh
    would have been told what it owed in rupees.

    The fix for that class of bug is not seven edits. It is a test that reads
    every string the application can print and fails on a symbol spelled out
    by hand. Docstrings are excluded, because explaining the rule needs to
    name the thing.
    """
    import ast
    import pathlib

    symbols = {country.currency_symbol for country in countries.COUNTRIES}
    symbols.add("\u20a8")  # the rupee sign

    offenders: list[str] = []

    for path in sorted(pathlib.Path("app").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

        # Docstrings are bare string expressions. Collect them so the walk
        # below can tell "the rule says Rs" from "the output says Rs".
        docstrings = set()
        for node in ast.walk(tree):
            body = getattr(node, "body", None)
            if not isinstance(body, list) or not body:
                continue
            first = body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                if isinstance(first.value.value, str):
                    docstrings.add(id(first.value))

        for node in ast.walk(tree):
            if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
                continue
            if id(node) in docstrings:
                continue
            for symbol in symbols:
                # A symbol followed by a space is a price being written.
                # "Rs" inside a word, or a bare slug, is not.
                if f"{symbol} " in node.value:
                    offenders.append(
                        f"{path.as_posix()}:{node.lineno} {node.value[:60]!r}"
                    )
                    break

    assert not offenders, (
        "these strings spell out a currency symbol instead of asking "
        "app/countries.py for one:\n  " + "\n  ".join(offenders)
    )


def test_the_landing_page_names_only_sources_we_collect():
    """web/lib/landing.ts lists, per open market, sources the landing page
    names to a stranger. Each must be an enabled source for one of that
    market's countries, so the page cannot advertise a feed we do not have;
    and the open markets together must be exactly the launched ones."""
    import pathlib
    import re

    with open("config/sources.yaml", encoding="utf-8") as handle:
        config = yaml.safe_load(handle)
    enabled = {
        (source["name"], (source.get("country") or "PK").upper())
        for source in config.get("sources", [])
        if source.get("enabled")
    }

    text = pathlib.Path("web/lib/landing.ts").read_text(encoding="utf-8")
    blocks = re.findall(
        r"countries: \[([^\]]*)\],\s*open: (true|false),\s*sources: \[([^\]]*)\]", text
    )
    assert blocks, "could not read LANDING_MARKETS"
    opened: set[str] = set()
    for codes_text, is_open, sources_text in blocks:
        codes = set(re.findall(r'"([A-Z]{2})"', codes_text))
        names = re.findall(r'"([^"]+)"', sources_text)
        if is_open == "true":
            opened |= codes
            assert names, codes
            for name in names:
                assert any((name, code) in enabled for code in codes), (name, codes)
        else:
            assert not names, "a market that is not open names no sources"
    assert opened == {country.code for country in countries.launched_countries()}


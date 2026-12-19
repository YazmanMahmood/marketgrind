"""The markets MarketGrind can serve, and what each one implies.

Until now "Pakistan" was not a value anywhere -- it was an assumption spread
across a timezone default, two column names ending in `_pkr`, an API field
called `pkrLow`, and a source list. None of those could be changed per
business, so a Riyadh contractor could not have been onboarded without a
schema migration and a break in the API contract.

This table makes the assumption a value. A business now carries a `country`
and a `currency`, both defaulting to Pakistan, and everything that formats
money reads them instead of assuming rupees.

**Defined is not launched.** A market is defined here with its currency,
timezone and languages so the schema, the formatters and the API can carry
it; it is *launched* -- offered at registration -- only once
`config/sources.yaml` has at least one source marked with its country code,
and the test in tests/test_countries.py fails the moment the two drift. As
of 2026-12-10 the six GCC markets are launched on one verified feed each
(Saudi Gazette, Emirates 24|7, Gulf Times, Times of Oman, Times Kuwait, News
of Bahrain); every source carries a `country`, and a reader is matched only
against articles from their own market.

**Minor units are not decoration.** Every currency here happens to use two,
but Gulf expansion runs into the Kuwaiti and Bahraini dinar at three, and a
money formatter that assumes two is wrong by a factor of ten. The field
exists so the assumption is written down rather than implied.

**Neither is the grouping system.** Lakh and crore are not a property of the
rupee, they are the South Asian numbering system, and they are the trap a
symbol swap leaves behind: swapping "Rs" for "SR" and printing "SR 1.2 crore"
to a reader in Riyadh is worse than printing rupees, because it looks
deliberate. Pakistan groups in lakh and crore; the Gulf markets group in
thousands and millions. `grouping` carries that, so the one formatter can
serve both.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

#: The country a business belongs to when nothing says otherwise, and the
#: only one currently launched.
DEFAULT_COUNTRY = "PK"

#: The currency that goes with it. Named separately because code that formats
#: money should not have to know which country is the default.
DEFAULT_CURRENCY = "PKR"


@dataclass(frozen=True)
class Country:
    """One market, and everything about it the application needs."""

    #: ISO 3166-1 alpha-2. Two characters, uppercase, and the key everywhere
    #: a country is stored.
    code: str
    name: str
    #: ISO 4217. Three characters, uppercase.
    currency: str
    #: What a price is written with in this market. "Rs" rather than the
    #: rupee sign, because "Rs" is what Pakistani reporting actually uses.
    currency_symbol: str
    #: Decimal places in this currency. Two everywhere so far; the Gulf
    #: dinars use three, which is why this is a field and not a constant.
    minor_units: int
    #: How large numbers are broken up here. "south_asian" is lakh and crore;
    #: "western" is thousands and millions. Not derivable from the currency --
    #: see the module docstring.
    grouping: str
    #: The timezone the market's business day runs on.
    timezone: str
    #: Languages a source in this market may publish in, most common first.
    #: The analysis pipeline already detects and translates; this says what
    #: to expect rather than what is permitted.
    languages: tuple[str, ...]
    #: Whether this market is served today. False means defined, not offered:
    #: no sources, so no feed. See the module docstring.
    launched: bool = False
    #: The locale whose number conventions this market writes in, as a BCP 47
    #: tag ("en-PK", "de-DE"). It decides the grouping and decimal separators
    #: and which side of the figure the symbol goes: Germany and France write
    #: "1.234,56 €", the Netherlands "€ 1.234,56". Babel reads it on the
    #: server and `Intl.NumberFormat` in the browser, and a shared fixture
    #: (tests/fixtures/money.json) holds the two to the same output. Content
    #: stays in English everywhere; only the numbers follow the market.
    locale: str = "en"
    #: Day-first ("dmy") or month-first ("mdy"). The one market that writes
    #: the month first is the United States. Lists always show the month by
    #: name, so the order is a convention, never an ambiguity.
    date_order: str = "dmy"
    #: Every zone a business in this market may be in, the default first. One
    #: for most markets; the United States and Australia span several, which
    #: is why a business carries its own timezone rather than its country's.
    timezones: tuple[str, ...] = ()

    @property
    def currency_label(self) -> str:
        """For a form that asks a business to confirm its currency."""
        return f"{self.currency} ({self.currency_symbol})"

    @property
    def babel_locale(self) -> str:
        """The same tag the way Babel spells it: underscores, not hyphens."""
        return self.locale.replace("-", "_")

    @property
    def all_timezones(self) -> tuple[str, ...]:
        return self.timezones or (self.timezone,)


COUNTRIES: tuple[Country, ...] = (
    Country(
        code="PK",
        name="Pakistan",
        currency="PKR",
        currency_symbol="Rs",
        minor_units=2,
        grouping="south_asian",
        timezone="Asia/Karachi",
        locale="en-PK",
        languages=("en", "ur"),
        launched=True,
    ),
    Country(
        code="SA",
        name="Saudi Arabia",
        currency="SAR",
        currency_symbol="SR",
        minor_units=2,
        grouping="western",
        timezone="Asia/Riyadh",
        locale="en-SA",
        languages=("ar", "en"),
        launched=True,
    ),
    Country(
        code="AE",
        name="United Arab Emirates",
        currency="AED",
        currency_symbol="AED",
        minor_units=2,
        grouping="western",
        timezone="Asia/Dubai",
        locale="en-AE",
        languages=("ar", "en"),
        launched=True,
    ),
    Country(
        code="QA",
        name="Qatar",
        currency="QAR",
        currency_symbol="QR",
        minor_units=2,
        grouping="western",
        timezone="Asia/Qatar",
        locale="en-QA",
        languages=("ar", "en"),
        launched=True,
    ),
    Country(
        code="OM",
        name="Oman",
        currency="OMR",
        currency_symbol="OMR",
        minor_units=3,
        grouping="western",
        timezone="Asia/Muscat",
        locale="en-OM",
        languages=("ar", "en"),
        launched=True,
    ),
    Country(
        code="KW",
        name="Kuwait",
        currency="KWD",
        currency_symbol="KD",
        minor_units=3,
        grouping="western",
        timezone="Asia/Kuwait",
        locale="en-KW",
        languages=("ar", "en"),
        launched=True,
    ),
    Country(
        code="BH",
        name="Bahrain",
        currency="BHD",
        currency_symbol="BD",
        minor_units=3,
        grouping="western",
        timezone="Asia/Bahrain",
        locale="en-BH",
        languages=("ar", "en"),
        launched=True,
    ),
    # -- defined for Stage 1 of the international work, launched by Stage 4 --
    # Each of these can carry a business, format its money and set its
    # clocks today. None is offered at registration until config/sources.yaml
    # has verified sources for it; tests/test_countries.py refuses a launch
    # without them. The euro is shared: `market_for` prefers the business's
    # own country when its currency matches, so a German business sees
    # "1.234,56 €" and an Irish one "€1,234.56" from the same currency code.
    Country(
        code="GB",
        name="United Kingdom",
        currency="GBP",
        currency_symbol="£",
        minor_units=2,
        grouping="western",
        timezone="Europe/London",
        locale="en-GB",
        languages=("en",),
    ),
    Country(
        code="IE",
        name="Ireland",
        currency="EUR",
        currency_symbol="€",
        minor_units=2,
        grouping="western",
        timezone="Europe/Dublin",
        locale="en-IE",
        languages=("en",),
    ),
    Country(
        code="AU",
        name="Australia",
        currency="AUD",
        # "A$" rather than "$": an exporter watching two dollar markets must
        # be able to tell them apart at a glance.
        currency_symbol="A$",
        minor_units=2,
        grouping="western",
        timezone="Australia/Sydney",
        locale="en-AU",
        languages=("en",),
        timezones=(
            "Australia/Sydney", "Australia/Melbourne", "Australia/Brisbane",
            "Australia/Perth", "Australia/Adelaide", "Australia/Darwin", "Australia/Hobart",
        ),
    ),
    Country(
        code="US",
        name="United States",
        currency="USD",
        currency_symbol="$",
        minor_units=2,
        grouping="western",
        timezone="America/New_York",
        locale="en-US",
        languages=("en",),
        date_order="mdy",
        timezones=(
            "America/New_York", "America/Chicago", "America/Denver", "America/Phoenix",
            "America/Los_Angeles", "America/Anchorage", "Pacific/Honolulu",
        ),
    ),
    Country(
        code="DE",
        name="Germany",
        currency="EUR",
        currency_symbol="€",
        minor_units=2,
        grouping="western",
        timezone="Europe/Berlin",
        locale="de-DE",
        languages=("de", "en"),
    ),
    Country(
        code="FR",
        name="France",
        currency="EUR",
        currency_symbol="€",
        minor_units=2,
        grouping="western",
        timezone="Europe/Paris",
        locale="fr-FR",
        languages=("fr", "en"),
    ),
    Country(
        code="NL",
        name="Netherlands",
        currency="EUR",
        currency_symbol="€",
        minor_units=2,
        grouping="western",
        timezone="Europe/Amsterdam",
        locale="nl-NL",
        languages=("nl", "en"),
    ),
    # -- defined for Stage 4; no verified source yet, so not launched ---------
    Country(
        code="BD",
        name="Bangladesh",
        currency="BDT",
        # "Tk" is what Bangladeshi business reporting writes.
        currency_symbol="Tk",
        minor_units=2,
        grouping="south_asian",
        timezone="Asia/Dhaka",
        locale="en-BD",
        languages=("bn", "en"),
    ),
    Country(
        code="KE",
        name="Kenya",
        currency="KES",
        currency_symbol="KSh",
        minor_units=2,
        grouping="western",
        timezone="Africa/Nairobi",
        locale="en-KE",
        languages=("en", "sw"),
    ),
)

#: Markets whose data-protection law treats a commenter's name or handle in
#: a public post as personal data worth keeping out of a business tool's
#: database: the EEA, Switzerland and the UK. Social collection stores no
#: such thing for a business here (app/social/collect.py). The same
#: geography as the Gemini rule below, listed once.
STRICT_PERSONAL_DATA: frozenset[str] = frozenset(
    {
        "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU",
        "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES",
        "SE", "IS", "LI", "NO", "CH", "GB",
    }
)


def strict_personal_data(code: str | None) -> bool:
    """Whether a business in this market must not store other people's
    handles or names read out of social posts."""
    return (code or "").strip().upper() in STRICT_PERSONAL_DATA


#: Markets where Google's Gemini API terms permit only the paid tier for an
#: application used there: the European Economic Area, Switzerland and the
#: United Kingdom (https://ai.google.dev/gemini-api/terms, "Use restrictions
#: for the unpaid services"). The LLM router reads this. Listed by code,
#: including EEA members this product has not defined, so a market defined
#: later does not have to remember to add itself.
PAID_GEMINI_ONLY: frozenset[str] = frozenset(
    {
        "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU",
        "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES",
        "SE",  # the EU
        "IS", "LI", "NO",  # the rest of the EEA
        "CH", "GB",
    }
)

_BY_CODE = {country.code: country for country in COUNTRIES}
# First defined wins where a currency is shared: Ireland for the euro, so a
# row with a currency and no country is written in English conventions.
_BY_CURRENCY: dict[str, Country] = {}
for _country in COUNTRIES:
    _BY_CURRENCY.setdefault(_country.currency, _country)


def by_code(code: str | None) -> Country:
    """The country with this code, falling back to the default.

    Falls back rather than raising, deliberately. This is called on every
    read path that formats money, and a profile carrying an unrecognised
    code -- a hand-edited row, a market we withdrew -- should degrade to
    showing Pakistani rupees, not take the page down.
    """
    if not code:
        return _BY_CODE[DEFAULT_COUNTRY]
    return _BY_CODE.get(code.strip().upper(), _BY_CODE[DEFAULT_COUNTRY])


def is_known(code: str | None) -> bool:
    """Whether this is a code we have, without the fallback hiding the answer.

    `by_code` is forgiving because rendering must not fail. Validation needs
    the unforgiving question, which is this one.
    """
    return bool(code) and code.strip().upper() in _BY_CODE


def currency_for(code: str | None) -> str:
    """The currency a business in this country keeps its books in."""
    return by_code(code).currency


def country_for_currency(currency: str | None) -> Country | None:
    """The market that uses this currency, if we have one."""
    if not currency:
        return None
    return _BY_CURRENCY.get(currency.strip().upper())


def launched_countries() -> tuple[Country, ...]:
    """The markets a business can actually register in today.

    What registration offers: those with sources behind them. The rest are
    defined so the schema and the formatters can carry them, and wait.
    """
    return tuple(country for country in COUNTRIES if country.launched)


def is_launched(code: str | None) -> bool:
    return by_code(code).launched if is_known(code) else False


def gemini_free_tier_allowed(code: str | None) -> bool:
    """Whether an unpaid Gemini key may serve a business in this market.

    False for the EEA, Switzerland and the UK, where Google's terms permit
    only the paid tier. An unknown code is treated as allowed because the
    product's default market is, and the router has a second gate on the
    task anyway.
    """
    return (code or "").strip().upper() not in PAID_GEMINI_ONLY


def _babel_locale(market: Country):
    """Babel's locale for this market, or plain English when it lacks one.

    Babel ships CLDR's main locales and not every regional variant; the Gulf
    markets' English variants are among the missing. English conventions
    are the right fallback there -- it is what their press writes in.
    """
    from babel import Locale, UnknownLocaleError

    try:
        return Locale.parse(market.babel_locale)
    except (UnknownLocaleError, ValueError):
        return Locale.parse("en")


def _digits(value: float, market: Country, places: int) -> str:
    """A number in this market's separators, with exactly `places` decimals."""
    from babel.numbers import format_decimal

    pattern = "#,##0" if places == 0 else "#,##0." + "0" * places
    return format_decimal(value, format=pattern, locale=_babel_locale(market))


#: A currency pattern that leads with the symbol, with or without a space.
_SYMBOL_FIRST = re.compile(r"^-?\u00a4(\s?)")


def _with_symbol(number: str, market: Country) -> str:
    """Put the market's symbol where its locale puts it.

    The locale's standard currency pattern says which side; the symbol is
    the market's own (so Saudi riyals read "SR", not "SAR"). A letter symbol
    before digits takes a space, as ICU's currency spacing rule gives: "Rs
    6,200" and "SR 6,200" but "£6,200" and "$6,200". A symbol after the
    number always takes one: "6.200 €".
    """
    pattern = _babel_locale(market).currency_formats["standard"].pattern.split(";")[0]
    symbol = market.currency_symbol
    lead = _SYMBOL_FIRST.match(pattern)
    if lead:
        space = " " if symbol[-1].isalpha() or lead.group(1) else ""
        return f"{symbol}{space}{number}"
    return f"{number} {symbol}"


def format_money(
    amount: float | None, country_code: str | None = None, currency: str | None = None
) -> str:
    """One amount, written the way this market writes it.

    Whole units only. Every figure this product shows is an estimate with a
    range around it wider than a decimal place, and printing "Rs 6,200.00"
    would claim a precision the arithmetic does not have. A negative keeps
    its sign in front of the whole thing, symbol included.
    """
    if amount is None:
        return ""
    market = market_for(currency, country_code) if currency else by_code(country_code)
    sign = "-" if amount < 0 else ""
    return sign + _with_symbol(_digits(abs(amount), market, 0), market)


def format_price(amount: float | None, currency: str | None, country_code: str | None = None) -> str:
    """An exact figure read out of an article, with its minor units.

    "Rs 272.50 per litre" is a quoted price, not an estimate; rounding it
    to the rupee would misquote the source. The decimals are the currency's
    own, which is three for the Gulf dinars, and the separators are the
    market's.
    """
    if amount is None:
        return ""
    market = market_for(currency, country_code)
    sign = "-" if amount < 0 else ""
    return sign + _with_symbol(_digits(abs(amount), market, market.minor_units), market)


def market_for(currency: str | None, country_code: str | None = None) -> Country:
    """The market whose conventions an amount should be written in.

    The business's own country when its currency is the one asked for --
    which is how a German and an Irish business write the same euro
    differently. Otherwise the currency's first market, since an estimate
    is stored with the currency it was computed in and that is the more
    specific fact; and the country alone for rows that predate the currency
    column or carry something we do not recognise.
    """
    wanted = (currency or "").strip().upper()
    if country_code and is_known(country_code):
        own = by_code(country_code)
        if not wanted or own.currency == wanted:
            return own
    return country_for_currency(wanted) or by_code(country_code)


def _three_figures(value: float, market: Country) -> str:
    """Three significant figures, never more, in the market's separators.

    Every number this formats is an estimate carrying a band of thirty per
    cent or so around it. A fourth digit would be claiming a precision the
    arithmetic does not have, and a reader would be right to believe it.
    """
    if value >= 10:
        return _digits(round(value), market, 0)
    return _digits(round(value, 1), market, 1)


def symbol_for(currency: str | None = None, country_code: str | None = None) -> str:
    """Just the symbol, for text that formats its own number.

    `format_money` and `abbreviate_money` own the whole string, which is
    right wherever a figure stands on its own. It is wrong inside a written
    sentence about a price read out of an article: "diesel rose from Rs 272.5
    to Rs 281.9" needs the paisa that `abbreviate_money` rounds away, and a
    commodity price is not an estimate carrying a thirty per cent band.

    So this returns the symbol and leaves the number to the caller. The
    temptation is to inline a literal instead, which is exactly how "Rs"
    ended up in seven explanation strings that a6a36b7 did not reach.
    """
    return market_for(currency, country_code).currency_symbol


def abbreviate_money(
    amount: float | None,
    currency: str | None = None,
    country_code: str | None = None,
) -> str:
    """An amount at a glance, written the way its own market writes it.

    The companion to `format_money`, which prints every digit. This one is
    for the interface, where "Rs 1.2 crore" is read at a glance and
    "Rs 12,000,000" has to be counted.

    The abbreviation follows the market's `grouping`, not its currency
    symbol. Printing lakh and crore to a reader in Riyadh under a Saudi riyal
    sign would be a symbol swap that changed nothing -- see the module
    docstring.

    An em dash for anything unparseable, because a dashboard tile showing
    "0" where the answer is "we do not know" is a lie a reader cannot see.
    """
    if amount is None:
        return "—"
    try:
        value = float(amount)
    except (TypeError, ValueError):
        return "—"

    market = market_for(currency, country_code)
    # A true minus, not a hyphen. These sit in large type beside a figure.
    sign = "−" if value < 0 else ""
    value = abs(value)

    number: str | None = None
    if market.grouping == "south_asian":
        if value >= 10_000_000:
            number = f"{_three_figures(value / 10_000_000, market)} crore"
        elif value >= 100_000:
            number = f"{_three_figures(value / 100_000, market)} lakh"
    else:
        if value >= 1_000_000_000:
            number = f"{_three_figures(value / 1_000_000_000, market)}bn"
        elif value >= 1_000_000:
            number = f"{_three_figures(value / 1_000_000, market)}m"

    if number is None:
        # To the nearest hundred above a thousand: the hundreds digit of an
        # estimate is already further than the arithmetic can honestly see.
        number = _digits(round(value, -2) if value >= 1000 else round(value), market, 0)
    return sign + _with_symbol(number, market)

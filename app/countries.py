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

    @property
    def currency_label(self) -> str:
        """For a form that asks a business to confirm its currency."""
        return f"{self.currency} ({self.currency_symbol})"


COUNTRIES: tuple[Country, ...] = (
    Country(
        code="PK",
        name="Pakistan",
        currency="PKR",
        currency_symbol="Rs",
        minor_units=2,
        grouping="south_asian",
        timezone="Asia/Karachi",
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
        languages=("ar", "en"),
        launched=True,
    ),
)

_BY_CODE = {country.code: country for country in COUNTRIES}
_BY_CURRENCY = {country.currency: country for country in COUNTRIES}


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

    What registration offers. Pakistan alone, until another market has
    sources behind it.
    """
    return tuple(country for country in COUNTRIES if country.launched)


def is_launched(code: str | None) -> bool:
    return by_code(code).launched if is_known(code) else False


def format_money(amount: float | None, country_code: str | None = None) -> str:
    """One amount, written the way this market writes it.

    Whole units only. Every figure this product shows is an estimate with a
    range around it wider than a decimal place, and printing "Rs 6,200.00"
    would claim a precision the arithmetic does not have.
    """
    if amount is None:
        return ""
    country = by_code(country_code)
    return f"{country.currency_symbol} {amount:,.0f}"


def market_for(currency: str | None, country_code: str | None = None) -> Country:
    """The market whose conventions an amount should be written in.

    Currency first, country second. A business keeps its books in a currency,
    and an estimate is stored with the currency it was computed in -- that is
    the more specific fact. The country is the fallback for rows that predate
    the currency column or carry something we do not recognise.
    """
    return country_for_currency(currency) or by_code(country_code)


def _three_figures(value: float) -> str:
    """Three significant figures, never more.

    Every number this formats is an estimate carrying a band of thirty per
    cent or so around it. A fourth digit would be claiming a precision the
    arithmetic does not have, and a reader would be right to believe it.
    """
    if value >= 100:
        return f"{value:,.0f}"
    if value >= 10:
        return f"{value:.0f}"
    return f"{value:.1f}"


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
    symbol = market.currency_symbol
    # A true minus, not a hyphen. These sit in large type beside a figure.
    sign = "−" if value < 0 else ""
    value = abs(value)

    if market.grouping == "south_asian":
        if value >= 10_000_000:
            return f"{sign}{symbol} {_three_figures(value / 10_000_000)} crore"
        if value >= 100_000:
            return f"{sign}{symbol} {_three_figures(value / 100_000)} lakh"
    else:
        if value >= 1_000_000_000:
            return f"{sign}{symbol} {_three_figures(value / 1_000_000_000)}bn"
        if value >= 1_000_000:
            return f"{sign}{symbol} {_three_figures(value / 1_000_000)}m"

    if value >= 1000:
        # To the nearest hundred: the hundreds digit of an estimate is
        # already further than the arithmetic can honestly see.
        return f"{sign}{symbol} {round(value, -2):,.0f}"
    return f"{sign}{symbol} {value:,.0f}"

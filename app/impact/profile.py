"""Turning a business profile into the numbers the formulas work from.

The formulas need two things from a user: a **monthly cost base** in rupees,
and an **exposure share** -- what proportion of that cost the news in question
can actually reach. This module produces both, and is explicit about which
parts of them it had to assume.

Two decisions here are worth stating, because they shape every figure a user
ever sees.

**The revenue band becomes a single number, not a range.** Somebody who told
us "5 to 25 million a month" has given us a five-fold span. Multiplying that
span by a coefficient span would produce "between Rs 9,000 and Rs 400,000",
which is arithmetically defensible and completely useless. So the band
collapses to its geometric midpoint -- geometric, not arithmetic, because firm
sizes are spread roughly log-normally and the arithmetic middle of 5 and 25
million sits well above the typical member of that band. The assumption is
then stated in words on the card, with an invitation to give an exact figure.

**The cost base uses the middle of `cost_to_revenue`, not its range.** The
width of an estimate should mean one thing: how uncertain we are about the
mechanism the article describes. Widening it again for the cost base would
blur that into noise and make the percentage-of-cost figure ambiguous -- a
percentage of which cost base? The assumption is stated instead.

Everything leaves here as `float`. The columns are `Numeric` and SQLAlchemy
hands back `Decimal`, which cannot be multiplied by a float without raising.
These are estimates carrying a thirty per cent band; decimal exactness would
be precision theatre, and the one place exactness matters -- the stored
result -- is converted back at the boundary.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from app.countries import DEFAULT_CURRENCY, abbreviate_money
from app.impact.coefficients import Coefficients
from app.models.enums import RevenueRange
from app.models.user import BusinessProfile

#: Monthly revenue in rupees, as the bounds of each band the user can pick.
#: `over_100m` has no real upper bound; 250 million is where we stop, and a
#: business bigger than that should be giving us an exact figure anyway.
REVENUE_BANDS: dict[RevenueRange, tuple[float, float]] = {
    RevenueRange.UNDER_1M: (300_000, 1_000_000),
    RevenueRange.R1M_5M: (1_000_000, 5_000_000),
    RevenueRange.R5M_25M: (5_000_000, 25_000_000),
    RevenueRange.R25M_100M: (25_000_000, 100_000_000),
    RevenueRange.OVER_100M: (100_000_000, 250_000_000),
}


def _as_float(value, default: float = 0.0) -> float:
    """A Numeric column, or anything else, as a plain float."""
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


@dataclass
class Exposure:
    """One business, reduced to the numbers a formula can multiply.

    Shares are fractions of total monthly cost, not percentages: the formulas
    read better without a division by a hundred on every line, and dividing
    once here is one place for that mistake to live rather than seven.
    """

    industry: str = ""
    #: What every figure on this Exposure is denominated in, and what the
    #: formulas' explanations must say. Carried here rather than looked up
    #: in `formulas.py`, which has no profile and should not acquire one.
    currency: str = DEFAULT_CURRENCY
    monthly_cost: float | None = None
    monthly_revenue: float | None = None
    #: True when the user gave an exact revenue figure rather than a band.
    revenue_is_exact: bool = False
    #: The assumed cost-to-revenue ratio used to get from one to the other.
    cost_ratio: float = 0.0

    fuel_transport: float = 0.0
    raw_materials: float = 0.0
    energy: float = 0.0
    labour: float = 0.0
    other: float = 0.0

    imported_materials: float = 0.0
    usd_exposure: float = 0.0
    borrowings: float | None = None
    has_foreign_debt: bool = False

    materials_text: str = ""
    cost_mix_total: float = 0.0
    assumptions: list[str] = field(default_factory=list)

    @property
    def has_cost_mix(self) -> bool:
        """Whether the user has told us how their money is spent at all."""
        return self.cost_mix_total > 0

    @property
    def knows_money(self) -> bool:
        """Whether we can put a rupee figure on anything.

        False means the percentage-of-cost answer is still available and still
        worth showing -- it needs no revenue at all.
        """
        return self.monthly_cost is not None and self.monthly_cost > 0

    @property
    def import_share_of_cost(self) -> float:
        """The share of total cost settled in dollars, however we can get it.

        Most people answer "what share of your materials is imported" and skip
        "what share of your total cost is in dollars", because the first is a
        question about their buying and the second is a question about their
        accounts. Taking the larger of the two reads both answers rather than
        punishing somebody for filling in the easier one.
        """
        from_materials = self.raw_materials * self.imported_materials
        return max(self.usd_exposure, from_materials)


def can_price(profile: BusinessProfile | None) -> bool:
    """Whether a money figure can be put on a change for this business.

    One answer, used by every page that says so. The overview used to ask
    for a cost mix and the ledger for an exact monthly revenue, while the
    estimator itself prices whenever `revenue_of` finds a figure or a
    band -- so a reader with a band but no exact figure was told "cannot
    price" on one page beside figures on the next.
    """
    return profile is not None and revenue_of(profile)[0] is not None


def revenue_of(profile: BusinessProfile) -> tuple[float | None, bool, str]:
    """Monthly revenue in the business's own currency: the value, whether it
    is exact, and why.

    Returns `(None, False, reason)` when the user has disclosed neither an
    exact figure nor a band -- which is a perfectly reasonable thing for them
    to decline, and which the card then says plainly.
    """
    currency = profile.currency or DEFAULT_CURRENCY
    exact = _as_float(profile.monthly_revenue, 0.0)
    if exact > 0:
        return exact, True, "the monthly revenue figure you gave us"

    band = REVENUE_BANDS.get(profile.revenue_range)
    if band is None:
        return None, False, "you have not told us what you turn over"

    # Geometric, not arithmetic: see the module docstring.
    midpoint = math.sqrt(band[0] * band[1])
    return midpoint, False, (
        f"the middle of the {_band_words(band, currency)} a month band you chose"
    )


def _band_words(band: tuple[float, float], currency: str | None = None) -> str:
    """The revenue band a business picked, in its own market's words.

    Delegates to `abbreviate_money`, which knows that lakh and crore are the
    South Asian numbering system rather than a property of the rupee. This
    used to write "Rs ... lakh" whatever the currency, and it is read back to
    the owner as an assumption on every estimate -- so a business in Riyadh
    was told we had assumed a figure in a currency and a counting system
    neither of which were theirs.
    """
    return (
        f"{abbreviate_money(band[0], currency)}"
        f"–{abbreviate_money(band[1], currency)}"
    )


def exposure_of(profile: BusinessProfile | None, coefficients: Coefficients) -> Exposure:
    """Everything the formulas need about one business, in plain floats.

    A missing profile is not an error: it produces an Exposure that knows
    nothing, every formula then reports itself unestimable with a reason, and
    the page tells the user which question to answer.
    """
    ratio_dial = coefficients.get("cost_to_revenue")
    # The middle of the dial, deliberately -- see the module docstring. Read
    # before the profile is looked at, because the cost ratio is a property of
    # the coefficient and not of the business: a formula whose answer does not
    # depend on revenue (a tax rate change, as a share of cost) still needs it,
    # and still works for somebody we know nothing about.
    cost_ratio = (ratio_dial.low + ratio_dial.high) / 2

    if profile is None:
        return Exposure(
            cost_ratio=cost_ratio,
            assumptions=["We have nothing about your business yet."],
        )

    revenue, exact, basis = revenue_of(profile)
    monthly_cost = revenue * cost_ratio if revenue else None

    exposure = Exposure(
        industry=(profile.industry or "").strip().lower(),
        currency=profile.currency or DEFAULT_CURRENCY,
        monthly_cost=monthly_cost,
        monthly_revenue=revenue,
        revenue_is_exact=exact,
        cost_ratio=cost_ratio,
        fuel_transport=_as_float(profile.pct_fuel_transport) / 100,
        raw_materials=_as_float(profile.pct_raw_materials) / 100,
        energy=_as_float(profile.pct_energy) / 100,
        labour=_as_float(profile.pct_labour) / 100,
        other=_as_float(profile.pct_other) / 100,
        imported_materials=_as_float(profile.pct_imported_materials) / 100,
        usd_exposure=_as_float(profile.pct_usd_exposure) / 100,
        # None and zero are different answers and must stay different: "we
        # have not asked you what you owe" produces a refusal, and "you owe
        # nothing" produces an estimate of exactly nothing.
        borrowings=(
            None if profile.borrowings is None else _as_float(profile.borrowings)
        ),
        has_foreign_debt=bool(profile.has_foreign_debt),
        materials_text=(profile.main_materials or "").lower(),
        cost_mix_total=profile.cost_mix_total,
    )

    if revenue is not None:
        exposure.assumptions.append(
            f"Your monthly cost is taken as {cost_ratio:.0%} of revenue, using {basis}."
            + ("" if exact else " Give us an exact figure in settings for a tighter one.")
        )
    else:
        exposure.assumptions.append(
            "You have not told us what you turn over, so this is shown only as a "
            "share of your costs, not in rupees."
        )

    # A cost mix that does not add to a hundred is not rejected anywhere -- a
    # user who types 95 should finish the form rather than fight it -- so the
    # shortfall is reported here instead. Both directions are worth saying:
    # under a hundred means we are estimating conservatively, over it means
    # every figure is slightly overstated.
    total = exposure.cost_mix_total
    if 0 < total < 95:
        exposure.assumptions.append(
            f"Your cost breakdown adds up to {total:g}%, so anything resting on it "
            "is on the low side."
        )
    elif total > 105:
        exposure.assumptions.append(
            f"Your cost breakdown adds up to {total:g}%, so anything resting on it "
            "is on the high side."
        )

    return exposure


#: What to say when a profile field the formula needs has not been filled in.
#: One wording per field, because "your profile is incomplete" tells a user
#: nothing about which question to go and answer.
MISSING: dict[str, str] = {
    "fuel_transport": (
        "We need to know roughly what share of your costs goes on fuel and "
        "transport. Add it in settings and this will fill itself in."
    ),
    "imports": (
        "We need to know roughly how much of what you buy is imported or paid "
        "for in dollars. Add it in settings and this will fill itself in."
    ),
    "raw_materials": (
        "We need to know roughly what share of your costs goes on raw "
        "materials. Add it in settings and this will fill itself in."
    ),
    "borrowings": (
        "We need to know roughly what you owe the bank before we can say what a "
        "rate change costs you. Add it in settings — it stays private, and it is "
        "the only way to turn a rate decision into a number."
    ),
    "revenue": (
        "We need a rough monthly revenue before we can put this in rupees."
    ),
}

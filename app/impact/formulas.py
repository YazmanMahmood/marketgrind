"""The arithmetic. One function per topic we are willing to put money against.

Everything in this file is a pure function of plain numbers. No database, no
ORM objects, no clock, no configuration. That is deliberate and it is the
whole reason the figures are checkable: `tests/test_impact.py` can work a
fuel revision out by hand and assert the code agrees, which is not something
you can do against a function that needs a session.

The shape of every formula is the same:

    change the article reports  x  the share of your cost it can reach
                                x  how much of it actually lands

The first comes from an `ExtractedFact`, which the model read out of the
article and `app/analysis/verify.py` checked back against the text. The second
comes from the user's own profile. The third is a coefficient -- a low and a
high, because it is the part nobody knows exactly, and the gap between them is
the width of the answer.

Sign convention, used everywhere: **positive means it costs you more**,
negative means it saves you money. A diesel price cut comes out negative, and
the interface words it as a saving.

When a formula cannot answer, it says so and says why, in a sentence written
for the person reading it rather than for a log. `Outcome.cannot` is that
path, and it is a correct answer -- the product promised not to guess.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from app.countries import DEFAULT_CURRENCY, symbol_for
from app.models.enums import Confidence, Direction, Topic

# -- units -------------------------------------------------------------------

#: Units whose magnitude is already a percentage of something.
PERCENT_UNITS = frozenset(
    {"percent", "%", "pct", "percentage", "percentage_points", "percentage_point", "pp"}
)
#: Hundredths of a percentage point. SBP and the papers both use them.
BASIS_POINT_UNITS = frozenset({"bps", "basis_points", "basis_point", "bp"})

#: Units whose magnitude is an absolute step on the same scale as the level,
#: so that `level - step` really is the level before it. Everything except the
#: ambiguous ones below qualifies: Rs 2 off Rs 313 a litre is Rs 311.
#:
#: "percent" is deliberately excluded. "Petrol rose 5% to Rs313" and "the rate
#: rose 5 points to 21%" arrive as the same three fields and mean different
#: arithmetic, and guessing between them is exactly what this product does
#: not do. Percentage *points* are safe and are not excluded: they are an
#: absolute step on a scale that happens to be measured in percent.
AMBIGUOUS_FOR_SUBTRACTION = (
    frozenset({"percent", "%", "pct", "percentage"}) | BASIS_POINT_UNITS
)

#: What counts as a fuel price for the fuel formula, in the order we would
#: rather have them. Diesel first: a business moves goods on diesel, and a
#: petrol-only revision touches the owner's car more than the company's costs.
FUEL_COMMODITIES = (
    "diesel",
    "hsd",
    "high speed diesel",
    "high_speed_diesel",
    "petrol",
    "motor spirit",
    "ms",
    "light diesel",
    "lpg",
    "kerosene",
)

#: What counts as the rupee's rate against the dollar.
FX_COMMODITIES = (
    "usd_pkr",
    "usd/pkr",
    "pkr_usd",
    "usd",
    "dollar",
    "us dollar",
    "exchange rate",
    "rupee",
    "interbank rate",
)

#: Units that identify what a figure is about when the commodity name does
#: not. A real Business Recorder story came back with `commodity` empty and
#: `unit` "PKR_per_USD" -- the model had named the article's subject in the
#: evidence sentence and left the field blank, which is a perfectly reasonable
#: reading of "the local unit closed at 276.35". Matching on the name alone
#: threw that fact away and told the reader we had no exchange rate to work
#: from, with the rate sitting right there in the row.
UNIT_IDENTIFIES: dict[str, tuple[str, ...]] = {
    "pkr_per_usd": FX_COMMODITIES,
    "pkr/usd": FX_COMMODITIES,
    "usd_pkr": FX_COMMODITIES,
    "pkr_per_litre": FUEL_COMMODITIES,
    "pkr_per_liter": FUEL_COMMODITIES,
}

#: What counts as the policy rate.
RATE_COMMODITIES = (
    "policy_rate",
    "policy rate",
    "interest_rate",
    "interest rate",
    "discount rate",
    "kibor",
)


# -- the pieces --------------------------------------------------------------


@dataclass(frozen=True)
class Band:
    """A low and a high. Never a single number: see the module docstring."""

    low: float
    high: float

    def scaled(self, factor: float) -> Band:
        """Multiplied through, then put back in order.

        Ordering matters because a negative factor swaps the ends. Without it,
        a diesel price *cut* would come out with its low above its high and
        read as "between Rs 0 and minus Rs 4,000" on the card.
        """
        return Band(self.low * factor, self.high * factor).ordered

    @property
    def ordered(self) -> Band:
        return self if self.low <= self.high else Band(self.high, self.low)

    @property
    def mid(self) -> float:
        return (self.low + self.high) / 2

    @property
    def is_zero(self) -> bool:
        return self.low == 0 and self.high == 0

    @property
    def costs_money(self) -> bool:
        """True when the midpoint is an extra cost rather than a saving."""
        return self.mid > 0

    @property
    def relative_width(self) -> float:
        """How wide the band is against its own midpoint. Feeds confidence."""
        middle = abs(self.mid)
        if middle == 0:
            return 0.0
        return abs(self.high - self.low) / middle


def money_range(low, high) -> tuple[float, float]:
    """Two ends of a money band as (smaller, larger), signs dropped.

    A saving is a negative band, so dropping the sign reverses its ends.
    Printed in stored order it reads "Rs 3,800 to Rs 2,400", which looks like
    a mistake and undermines the figure beside it.

    This lives here, in one place, because that bug has now been fixed three
    times in three different renderings of the same band -- the alert card,
    the dashboard line, and the text handed to the assistant. The fourth
    caller should not have to rediscover it.
    """
    first, second = abs(float(low or 0)), abs(float(high or 0))
    return (first, second) if first <= second else (second, first)


@dataclass(frozen=True)
class FactView:
    """One extracted fact, flattened to plain types.

    The formulas take these rather than `ExtractedFact` rows so that a test
    can build one in a line and so that nothing in this file can accidentally
    reach back into the database.
    """

    commodity: str = ""
    direction: str | None = None
    magnitude: float | None = None
    unit: str = ""
    previous_value: float | None = None
    new_value: float | None = None
    effective_date: dt.date | None = None
    evidence: str | None = None
    fact_id: int | None = None
    #: What the figure was quoted in, off the fact's own row rather than off
    #: the reader's profile. A dollar price in a Pakistani article is still a
    #: dollar price, and writing "Rs" in front of it would be a new claim.
    currency: str = DEFAULT_CURRENCY

    @property
    def symbol(self) -> str:
        """For an explanation that formats its own number.

        A commodity price needs the paisa that `abbreviate_money` rounds
        away -- diesel at 272.5 a litre is not "Rs 273" -- so the symbol
        comes from here and the number stays the caller's.
        """
        return symbol_for(self.currency)

    @classmethod
    def of(cls, row) -> FactView:
        """From an `ExtractedFact` row."""

        def number(value):
            return None if value is None else float(value)

        return cls(
            currency=(getattr(row, "currency", None) or DEFAULT_CURRENCY),
            commodity=(row.commodity or "").strip().lower().replace("_", " "),
            direction=row.direction.value if row.direction else None,
            magnitude=number(row.magnitude),
            unit=(row.unit or "").strip().lower(),
            previous_value=number(row.previous_value),
            new_value=number(row.new_value),
            effective_date=row.effective_date,
            evidence=row.evidence,
            fact_id=row.id,
        )

    def as_record(self) -> dict:
        """What is copied into `impact_estimates.facts_used`.

        The whole fact, including the evidence sentence, so that months later
        the row explains itself without a join to an article that may since
        have been re-analysed.
        """
        return {
            "id": self.fact_id,
            "commodity": self.commodity,
            "direction": self.direction,
            "magnitude": self.magnitude,
            "unit": self.unit,
            "previous_value": self.previous_value,
            "new_value": self.new_value,
            "effective_date": (
                self.effective_date.isoformat() if self.effective_date else None
            ),
            "evidence": self.evidence,
        }

    @property
    def label(self) -> str:
        return self.commodity or "the figure"


@dataclass(frozen=True)
class Change:
    """What a fact says actually changed, in the two forms formulas need.

    `relative` is a fraction: 0.038 means the price went up 3.8%.
    `points` is in percentage points: -2.0 means a rate came down two points.

    Both are signed, and a fact often yields only one of them. A fuel price
    with a before and an after gives a relative change; a duty notification
    that states "raised by 5 percentage points" gives points and no base to
    work a relative change from.
    """

    relative: float | None = None
    points: float | None = None
    is_zero: bool = False


def _signed(magnitude: float, direction: str | None) -> float | None:
    """The magnitude with the direction's sign, or None if we cannot tell.

    A magnitude with no direction is genuinely ambiguous -- "sales tax changed
    by 2 points" could go either way -- and guessing at it is exactly what
    this product does not do.
    """
    if direction == Direction.UP.value:
        return abs(magnitude)
    if direction == Direction.DOWN.value:
        return -abs(magnitude)
    if direction == Direction.UNCHANGED.value:
        return 0.0
    return None


def change_of(fact: FactView) -> Change | None:
    """Read a fact as a change. None when it does not describe one.

    The before-and-after pair is preferred over the stated magnitude whenever
    both are present, because `verify.py` discards any figure the model worked
    out for itself -- so the two prices are the numbers that were really in
    the article, and the difference between them is arithmetic we are doing
    here, in Python, which is where it belongs.
    """
    previous, new = fact.previous_value, fact.new_value

    # The base price, when the article gave the new one and the size of the
    # step but not the old one. "Petrol up Rs2 to Rs313" is how a Pakistani
    # paper writes a fuel revision almost every time, and Rs 311 is nowhere in
    # that sentence -- so the model cannot report it, and `verify.py` would
    # throw it away if it tried. Both numbers here were read from the article;
    # the subtraction between them is ours, done in Python, which is the whole
    # arrangement the README describes. Without this the estimator refuses the
    # commonest headline it will ever see.
    if previous is None and new is not None and fact.magnitude is not None:
        if fact.unit not in AMBIGUOUS_FOR_SUBTRACTION:
            step = _signed(fact.magnitude, fact.direction)
            if step is not None:
                previous = new - step

    if previous is not None and new is not None:
        points = new - previous
        relative = (new - previous) / previous if previous else None
        return Change(relative=relative, points=points, is_zero=points == 0)

    if fact.direction == Direction.UNCHANGED.value:
        return Change(relative=0.0, points=0.0, is_zero=True)

    if fact.magnitude is None:
        return None

    signed = _signed(fact.magnitude, fact.direction)
    if signed is None:
        return None

    if fact.unit in BASIS_POINT_UNITS:
        return Change(relative=signed / 10_000, points=signed / 100)
    if fact.unit in PERCENT_UNITS:
        return Change(relative=signed / 100, points=signed)
    # An absolute amount -- Rs 9.50 a litre -- with nothing to measure it
    # against. Real, but not a percentage of anything.
    return Change(relative=None, points=None)


def pick(
    facts: list[FactView], names: tuple[str, ...], needs: str | None = None
) -> FactView | None:
    """The first fact about one of these things that answers the question.

    Names are tried in order, so the caller's preference -- diesel before
    petrol -- decides, rather than whichever fact the model happened to
    extract first.

    `needs` is what the formula must have: "relative" for a percentage change,
    "points" for a change in percentage points. A fact that cannot provide it
    is skipped rather than returned and then refused -- otherwise a diesel
    price quoted with no previous figure would block the petrol price quoted
    with one, and the reader would be told we could not estimate something we
    plainly could.
    """
    def usable(fact: FactView) -> bool:
        change = change_of(fact)
        if change is None:
            return False
        return not (needs and getattr(change, needs) is None)

    for name in names:
        for fact in facts:
            if name in fact.commodity and usable(fact):
                return fact

    # Nothing matched by name. A fact whose unit can only mean one thing is
    # still this formula's fact, even with the commodity field left empty.
    for fact in facts:
        if not fact.commodity and UNIT_IDENTIFIES.get(fact.unit) == names and usable(fact):
            return fact
    return None


# -- the answer --------------------------------------------------------------


@dataclass
class Outcome:
    """One formula's answer, before it is written down or rendered."""

    estimated: bool = False
    unestimable_reason: str | None = None

    #: Rupees a month. Positive is an extra cost.
    money: Band | None = None
    #: The same thing as a fraction of monthly cost.
    pct_of_cost: Band | None = None

    confidence: Confidence | None = None
    time_horizon: str | None = None
    effect_channel: str | None = None
    explanation: str = ""
    assumptions: list[str] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)
    facts_used: list[dict] = field(default_factory=list)

    @classmethod
    def cannot(cls, reason: str, facts: list[FactView] | None = None) -> Outcome:
        """No estimate, and the reason in words the reader can act on."""
        return cls(
            estimated=False,
            unestimable_reason=reason,
            facts_used=[fact.as_record() for fact in (facts or [])],
        )


#: Width thresholds, as a fraction of the band's own midpoint. Deliberately
#: strict: with the coefficients the code ships with, *nothing computed
#: reaches HIGH*. The narrowest dial here is fuel at 0.45-0.70, which is a
#: band 0.43 wide, and an estimate resting on a cost base we assumed does not
#: deserve to be called high confidence. HIGH becomes reachable only once
#: somebody has tuned a dial from real figures -- which is the point of making
#: them tunable, and makes the badge mean something when it does appear.
HIGH_CONFIDENCE_WIDTH = 0.30
MEDIUM_CONFIDENCE_WIDTH = 0.90


def confidence_for(*, exact_change: bool, band: Band, profile_complete: bool) -> Confidence:
    """How much to trust the number, from how it was arrived at.

    Three things pull it down: a change we had to infer rather than read as a
    before and an after, a profile with the relevant question unanswered, and
    a coefficient so wide that the answer barely narrows anything.
    """
    if not exact_change or not profile_complete:
        return Confidence.LOW
    if band.relative_width > MEDIUM_CONFIDENCE_WIDTH:
        return Confidence.LOW
    if band.relative_width > HIGH_CONFIDENCE_WIDTH:
        return Confidence.MEDIUM
    return Confidence.HIGH


def _percent(value: float) -> str:
    """A fraction as a readable percentage: 0.038 -> '3.8%'.

    A real move can be far smaller than two decimal places. The rupee closing
    a hundredth of a rupee up is a 0.0036% move, and printing that as "0.00%"
    reads as a bug in the sentence "the rupee strengthened 0.00%". Saying it
    is below the threshold is both true and legible.
    """
    scaled = abs(value) * 100
    if scaled >= 10:
        return f"{scaled:.0f}%"
    if scaled >= 1:
        return f"{scaled:.1f}%"
    if scaled >= 0.01:
        return f"{scaled:.2f}%"
    return "by less than 0.01%"


def _share(value: float) -> str:
    return f"{value * 100:.0f}%"


def _rose(change: float) -> str:
    return "rose" if change > 0 else "fell"


def _finish(
    outcome: Outcome,
    *,
    pct: Band,
    exposure,
    exact_change: bool,
    profile_complete: bool,
) -> Outcome:
    """Fill in the parts every formula computes the same way.

    The rupee figure is the percentage applied to the cost base, so the two
    can never disagree -- which they would within a week if each formula did
    its own multiplication.
    """
    outcome.estimated = True
    outcome.pct_of_cost = pct.ordered
    if exposure.knows_money:
        outcome.money = Band(
            pct.low * exposure.monthly_cost, pct.high * exposure.monthly_cost
        ).ordered
    outcome.confidence = confidence_for(
        exact_change=exact_change, band=pct, profile_complete=profile_complete
    )
    return outcome


# -- the formulas ------------------------------------------------------------


def fuel(facts: list[FactView], exposure, coefficients) -> Outcome:
    """A pump price revision against a business's transport costs.

    The fortnightly OGRA revision is the single most-read number in Pakistani
    business news, and the one where the gap between the headline and what it
    means to a particular business is widest. A 4% diesel rise is not a 4%
    cost rise for anybody: it is 4% of the part of the transport line that is
    fuel, which is itself a part of total cost.
    """
    fact = pick(facts, FUEL_COMMODITIES, needs="relative")
    if fact is None:
        partial = pick(facts, FUEL_COMMODITIES)
        if partial is not None:
            return Outcome.cannot(
                "The article gives the size of the change but not the price it "
                "changed from, so there is nothing to work a percentage out of.",
                [partial],
            )
        return Outcome.cannot(
            "The article does not give a fuel price we can work from.", facts
        )

    change = change_of(fact)

    if change.is_zero:
        return _unchanged(
            fact,
            "Fuel prices were left where they were, so nothing changes for your "
            "transport costs this fortnight.",
            horizon="immediate",
            channel="cost",
        )

    if exposure.fuel_transport <= 0:
        from app.impact.profile import MISSING

        return Outcome.cannot(MISSING["fuel_transport"], [fact])

    dial = coefficients.get("fuel_passthrough", Topic.FUEL)
    reach = change.relative * exposure.fuel_transport
    pct = Band(reach * dial.low, reach * dial.high)

    outcome = Outcome(
        time_horizon="immediate",
        effect_channel="cost",
        explanation=(
            f"{fact.label.capitalize()} {_rose(change.relative)} "
            f"{_percent(change.relative)}"
            + (
                f" ({fact.symbol} {fact.previous_value:g} to {fact.symbol} {fact.new_value:g})"
                if fact.previous_value and fact.new_value
                else ""
            )
            + f". Fuel and transport are {_share(exposure.fuel_transport)} of your "
            f"monthly costs, and between {_share(dial.low)} and {_share(dial.high)} "
            "of that line moves with the pump price."
        ),
        assumptions=[dial.description],
        actions=_actions_for(Topic.FUEL, change.relative > 0, fact),
        facts_used=[fact.as_record()],
    )
    return _finish(
        outcome,
        pct=pct,
        exposure=exposure,
        exact_change=fact.previous_value is not None and fact.new_value is not None,
        profile_complete=exposure.has_cost_mix,
    )


def exchange_rate(facts: list[FactView], exposure, coefficients) -> Outcome:
    """A rupee move against whatever a business settles in dollars.

    Reported the way the rate itself is quoted: PKR per USD. The rate going
    *up* is the rupee getting weaker, which makes imports dearer -- so an up
    move is a cost, the same direction as every other formula here.
    """
    fact = pick(facts, FX_COMMODITIES, needs="relative")
    if fact is None:
        partial = pick(facts, FX_COMMODITIES)
        if partial is not None:
            return Outcome.cannot(
                "The article gives the size of the move but not the rate it "
                "moved from, so there is nothing to work a percentage out of.",
                [partial],
            )
        return Outcome.cannot(
            "The article does not give an exchange rate we can work from.", facts
        )

    change = change_of(fact)

    if change.is_zero:
        return _unchanged(
            fact,
            "The rate closed where it opened, so nothing changes for what you "
            "pay for imports.",
            horizon="immediate",
            channel="cost",
        )

    share = exposure.import_share_of_cost
    if share <= 0:
        from app.impact.profile import MISSING

        return Outcome.cannot(MISSING["imports"], [fact])

    dial = coefficients.get("fx_passthrough", Topic.EXCHANGE_RATE)
    reach = change.relative * share
    pct = Band(reach * dial.low, reach * dial.high)

    weaker = change.relative > 0
    outcome = Outcome(
        time_horizon="1-3 months",
        effect_channel="cost",
        explanation=(
            f"The rupee {'weakened' if weaker else 'strengthened'} "
            f"{_percent(change.relative)}"
            + (
                f" ({fact.symbol} {fact.previous_value:g} to {fact.symbol} {fact.new_value:g} to the dollar)"
                if fact.previous_value and fact.new_value
                else ""
            )
            + f". About {_share(share)} of your monthly costs are settled in "
            f"dollars, and between {_share(dial.low)} and {_share(dial.high)} of a "
            "move like this reaches you within three months."
        ),
        assumptions=[dial.description],
        actions=_actions_for(Topic.EXCHANGE_RATE, weaker, fact),
        facts_used=[fact.as_record()],
    )
    if exposure.has_foreign_debt:
        outcome.assumptions.append(
            "This covers what you buy, not what you owe. You told us you have "
            "foreign-currency debt, and the repayments move with the rate too."
        )
    return _finish(
        outcome,
        pct=pct,
        exposure=exposure,
        exact_change=fact.previous_value is not None and fact.new_value is not None,
        profile_complete=exposure.has_cost_mix,
    )


def interest_rate(facts: list[FactView], exposure, coefficients) -> Outcome:
    """An SBP policy decision against what a business owes.

    The only formula here that works in rupees first rather than in shares of
    cost, because interest is a figure on a loan, not a slice of a cost mix.
    Without a borrowings figure there is genuinely nothing to compute, and the
    reason says which question to answer.
    """
    fact = pick(facts, RATE_COMMODITIES, needs="points")
    if fact is None:
        partial = pick(facts, RATE_COMMODITIES)
        if partial is not None:
            return Outcome.cannot(
                "The article gives the new rate but not the one it replaced, "
                "so there is no change to price.",
                [partial],
            )
        return Outcome.cannot(
            "The article does not give a rate we can work from.", facts
        )

    change = change_of(fact)

    if change.is_zero:
        return _unchanged(
            fact,
            "The State Bank held the rate, so your financing cost does not move.",
            horizon="immediate",
            channel="cost",
        )

    if exposure.borrowings is None:
        from app.impact.profile import MISSING

        return Outcome.cannot(MISSING["borrowings"], [fact])

    if exposure.borrowings == 0:
        return _unchanged(
            fact,
            "You told us you owe the bank nothing, so a change in the policy "
            "rate does not reach you directly.",
            horizon="immediate",
            channel="cost",
        )

    dial = coefficients.get("rate_passthrough", Topic.INTEREST_RATE_SBP)
    # Percentage points on an annual rate, spread over a month.
    monthly = exposure.borrowings * (change.points / 100) / 12
    money = Band(monthly * dial.low, monthly * dial.high).ordered

    up = change.points > 0
    outcome = Outcome(
        estimated=True,
        money=money,
        time_horizon="1-3 months",
        effect_channel="cost",
        explanation=(
            f"The rate {'rose' if up else 'came down'} {abs(change.points):g} "
            "percentage points"
            + (
                f" ({fact.previous_value:g}% to {fact.new_value:g}%)"
                if fact.previous_value is not None and fact.new_value is not None
                else ""
            )
            + f". On the {symbol_for(exposure.currency)} {exposure.borrowings:,.0f} you told us you owe, between "
            f"{_share(dial.low)} and {_share(dial.high)} of that reprices."
        ),
        assumptions=[dial.description],
        actions=_actions_for(Topic.INTEREST_RATE_SBP, up, fact),
        facts_used=[fact.as_record()],
    )
    if exposure.knows_money:
        outcome.pct_of_cost = Band(
            money.low / exposure.monthly_cost, money.high / exposure.monthly_cost
        ).ordered
    outcome.confidence = confidence_for(
        exact_change=True,
        band=money,
        # Borrowings is the field this formula needs, and we have it.
        profile_complete=True,
    )
    return outcome


def import_duty(facts: list[FactView], exposure, coefficients) -> Outcome:
    """A customs or regulatory duty change against imported inputs.

    The weakest of these formulas, and it says so. A notification names
    particular tariff headings; we know only that a business imports some
    share of its materials. The coefficient that bridges that gap is very
    wide, the confidence comes out low, and the card tells the reader that the
    honest answer may be nil.
    """
    fact = _first_with_points(facts)
    if fact is None:
        return Outcome.cannot(
            "The article does not give a duty rate we can work from.", facts
        )

    change = change_of(fact)
    if change is None or change.points is None:
        return Outcome.cannot(
            "The article gives the new duty but not the one it replaced, so "
            "there is no change to price.",
            [fact],
        )

    if change.is_zero:
        return _unchanged(
            fact,
            "The duty was left unchanged, so what you pay at the port does not move.",
            horizon="immediate",
            channel="cost",
        )

    imported = exposure.raw_materials * exposure.imported_materials
    if imported <= 0:
        from app.impact.profile import MISSING

        return Outcome.cannot(MISSING["imports"], [fact])

    dial = coefficients.get("duty_coverage", Topic.IMPORT_DUTY_CUSTOMS)
    reach = (change.points / 100) * imported
    pct = Band(reach * dial.low, reach * dial.high)

    up = change.points > 0
    outcome = Outcome(
        time_horizon="1-3 months",
        effect_channel="cost",
        explanation=(
            f"Duty on {fact.label} {'went up' if up else 'came down'} "
            f"{abs(change.points):g} percentage points. Imported materials are "
            f"about {_share(imported)} of your monthly costs, and we have assumed "
            f"this notification touches between {_share(dial.low)} and "
            f"{_share(dial.high)} of what you bring in."
        ),
        assumptions=[
            dial.description,
            "If the goods named in the notification are not ones you import, the "
            "real answer is nothing at all.",
        ],
        actions=_actions_for(Topic.IMPORT_DUTY_CUSTOMS, up, fact),
        facts_used=[fact.as_record()],
    )
    return _finish(
        outcome,
        pct=pct,
        exposure=exposure,
        exact_change=fact.previous_value is not None and fact.new_value is not None,
        profile_complete=exposure.has_cost_mix,
    )


def tax(facts: list[FactView], exposure, coefficients) -> Outcome:
    """An FBR rate change against turnover.

    Worked against revenue rather than cost, because that is what a sales tax
    rate multiplies. The question the coefficient answers is how much of a
    rise a business ends up wearing instead of charging on -- which is a
    commercial question, not an arithmetic one, hence the width.
    """
    fact = _first_with_points(facts)
    if fact is None:
        return Outcome.cannot(
            "The article does not give a tax rate we can work from.", facts
        )

    change = change_of(fact)
    if change is None or change.points is None:
        return Outcome.cannot(
            "The article gives the new rate but not the one it replaced, so "
            "there is no change to price.",
            [fact],
        )

    if change.is_zero:
        return _unchanged(
            fact,
            "The rate was left unchanged, so nothing moves on your invoices.",
            horizon="immediate",
            channel="demand",
        )

    dial = coefficients.get("tax_absorbed_share", Topic.TAX_FBR)
    up = change.points > 0

    outcome = Outcome(
        time_horizon="immediate",
        effect_channel="demand",
        explanation=(
            f"The rate on {fact.label} {'rose' if up else 'fell'} "
            f"{abs(change.points):g} percentage points. We have assumed you "
            f"absorb between {_share(dial.low)} and {_share(dial.high)} of that "
            "rather than passing it on."
        ),
        assumptions=[
            dial.description,
            "This is about what you charge, not what you buy. If you can pass the "
            "whole change on, the cost to you is nothing.",
        ],
        actions=_actions_for(Topic.TAX_FBR, up, fact),
        facts_used=[fact.as_record()],
    )

    # The share of cost is independent of revenue -- the revenue cancels --
    # so a user who has not told us their turnover still gets the percentage.
    on_revenue = Band(
        (change.points / 100) * dial.low, (change.points / 100) * dial.high
    ).ordered
    outcome.estimated = True
    outcome.pct_of_cost = on_revenue.scaled(1 / exposure.cost_ratio) if exposure.cost_ratio else None
    if exposure.monthly_revenue:
        outcome.money = on_revenue.scaled(exposure.monthly_revenue)
    outcome.confidence = confidence_for(
        exact_change=fact.previous_value is not None and fact.new_value is not None,
        band=on_revenue,
        profile_complete=exposure.monthly_revenue is not None,
    )
    return outcome


def commodity_prices(facts: list[FactView], exposure, coefficients) -> Outcome:
    """A named input price against the materials a business says it buys.

    The only formula that refuses on relevance rather than on arithmetic. A
    cement price rise is not a cost to a software house, and telling one it
    might be would be worse than saying nothing. So the commodity has to
    appear in what the user listed they buy -- and when it does not, the
    reason says which commodity it was, which is a far more useful sentence
    than "not applicable".
    """
    usable = [fact for fact in facts if _usable_relative(fact)]
    if not usable:
        return Outcome.cannot(
            "The article does not give a price we can work from.", facts
        )

    matched = next((fact for fact in usable if _buys(exposure, fact.commodity)), None)
    if matched is None:
        named = usable[0].label
        return Outcome.cannot(
            f"{named.capitalize()} is not one of the materials you told us you "
            "buy, so this should not change your costs. Add it in settings if "
            "it does.",
            usable,
        )

    change = change_of(matched)
    if change is None or change.relative is None:
        return Outcome.cannot(
            "The article gives the size of the change but not the price it "
            "changed from.",
            [matched],
        )

    if change.is_zero:
        return _unchanged(
            matched,
            f"The {matched.label} price held, so nothing changes for what you buy.",
            horizon="immediate",
            channel="cost",
        )

    if exposure.raw_materials <= 0:
        from app.impact.profile import MISSING

        return Outcome.cannot(MISSING["raw_materials"], [matched])

    dial = coefficients.get("material_share", Topic.COMMODITY_PRICES)
    reach = change.relative * exposure.raw_materials
    pct = Band(reach * dial.low, reach * dial.high)

    outcome = Outcome(
        time_horizon="1-3 months",
        effect_channel="cost",
        explanation=(
            f"{matched.label.capitalize()} {_rose(change.relative)} "
            f"{_percent(change.relative)}"
            + (
                f" ({matched.symbol} {matched.previous_value:g} to {matched.symbol} {matched.new_value:g})"
                if matched.previous_value and matched.new_value
                else ""
            )
            + f". Raw materials are {_share(exposure.raw_materials)} of your monthly "
            f"costs, and you listed {matched.label} among what you buy — we have "
            f"assumed it is between {_share(dial.low)} and {_share(dial.high)} of "
            "that spend."
        ),
        assumptions=[dial.description],
        actions=_actions_for(Topic.COMMODITY_PRICES, change.relative > 0, matched),
        facts_used=[matched.as_record()],
    )
    return _finish(
        outcome,
        pct=pct,
        exposure=exposure,
        exact_change=matched.previous_value is not None and matched.new_value is not None,
        profile_complete=exposure.has_cost_mix,
    )


#: Topic -> the function that prices it. Everything absent from this mapping
#: gets no money figure at all, which is the honest answer for a SECP circular.
FORMULAS = {
    Topic.FUEL: fuel,
    Topic.EXCHANGE_RATE: exchange_rate,
    Topic.INTEREST_RATE_SBP: interest_rate,
    Topic.IMPORT_DUTY_CUSTOMS: import_duty,
    Topic.TAX_FBR: tax,
    Topic.COMMODITY_PRICES: commodity_prices,
}


# -- shared helpers ----------------------------------------------------------


def _unchanged(fact: FactView, explanation: str, *, horizon: str, channel: str) -> Outcome:
    """Nothing moved, which is an answer rather than a failure.

    A policy rate held at 22% is real news and its cost to the reader is
    exactly zero. Reporting that confidently is more useful -- and more
    honest -- than refusing to say anything.
    """
    return Outcome(
        estimated=True,
        money=Band(0.0, 0.0),
        pct_of_cost=Band(0.0, 0.0),
        confidence=Confidence.HIGH,
        time_horizon=horizon,
        effect_channel=channel,
        explanation=explanation,
        assumptions=["Nothing in the figures changed, so there is nothing to pass on."],
        actions=[],
        facts_used=[fact.as_record()],
    )


def _first_with_points(facts: list[FactView]) -> FactView | None:
    """The first fact that describes a change in percentage points."""
    for fact in facts:
        change = change_of(fact)
        if change is not None and change.points is not None:
            return fact
    return None


def _usable_relative(fact: FactView) -> bool:
    change = change_of(fact)
    return change is not None and change.relative is not None


def _buys(exposure, commodity: str) -> bool:
    """Whether this commodity is one the user said they buy.

    Substring matching on free text, deliberately. The alternative is a
    controlled list of materials at onboarding, which would be more precise
    and would be filled in by nobody.
    """
    text = exposure.materials_text
    if not text or not commodity:
        return False
    for word in commodity.split():
        if len(word) < 3:
            continue
        if word in text or word.rstrip("s") in text:
            return True
    return False


#: Two or three things a reader could actually do, per topic and direction.
#: Concrete rather than "monitor the situation": the test of a suggestion is
#: whether somebody could do it this afternoon.
_ACTIONS: dict[tuple[Topic, bool], tuple[str, ...]] = {
    (Topic.FUEL, True): (
        "Check which quotes you have out that are still open — a price agreed "
        "last week was priced on last week's fuel.",
        "Ask your haulier whether their fuel surcharge has already moved, and "
        "when it takes effect.",
        "Work out the delivery cost per trip at the new price before you quote "
        "again.",
    ),
    (Topic.FUEL, False): (
        "A fall is the cheapest moment to lock a freight rate for the next "
        "quarter.",
        "Check that any fuel surcharge you are being charged comes down too.",
    ),
    (Topic.EXCHANGE_RATE, True): (
        "Price any order you have not yet confirmed at the new rate, not the "
        "one you quoted at.",
        "Ask your bank what forward cover on your next letter of credit would "
        "cost.",
        "Check how long your current stock lasts — that is how long you have "
        "before this lands.",
    ),
    (Topic.EXCHANGE_RATE, False): (
        "A stronger rupee is the moment to open a letter of credit you were "
        "going to open anyway.",
        "Check whether suppliers quoting in dollars will hold the lower rupee "
        "cost.",
    ),
    (Topic.INTEREST_RATE_SBP, True): (
        "Ask your bank when your facility reprices — the cost starts at the "
        "next reset, not today.",
        "Look at what you are financing on a running account that could be paid "
        "down instead.",
    ),
    (Topic.INTEREST_RATE_SBP, False): (
        "Ask your bank to confirm the new markup on your running finance in "
        "writing, and when it applies from.",
        "A cut is the moment to revisit a capital purchase you shelved.",
    ),
    (Topic.IMPORT_DUTY_CUSTOMS, True): (
        "Check the tariff headings in the notification against what is on your "
        "next invoice before the shipment sails.",
        "Ask your clearing agent what this does to the landed cost of goods "
        "already in transit.",
    ),
    (Topic.IMPORT_DUTY_CUSTOMS, False): (
        "Check whether goods already in transit can clear under the lower rate.",
        "Ask your clearing agent to confirm the new landed cost before you "
        "reprice.",
    ),
    (Topic.TAX_FBR, True): (
        "Check whether your invoices and your accounting software are using the "
        "new rate from the right date.",
        "Decide now whether you are charging this on or absorbing it — your "
        "next invoice makes the decision for you either way.",
    ),
    (Topic.TAX_FBR, False): (
        "Make sure your invoicing picks up the lower rate from the right date; "
        "overcharging tax is its own problem.",
    ),
    (Topic.COMMODITY_PRICES, True): (
        "Check what you have on order at the old price, and whether the "
        "supplier will hold it.",
        "Reprice any quote that is still open and includes this material.",
    ),
    (Topic.COMMODITY_PRICES, False): (
        "A fall is the moment to ask for a longer price hold on your next "
        "order.",
    ),
}


def _actions_for(topic: Topic, costs_more: bool, fact: FactView) -> list[str]:
    actions = list(_ACTIONS.get((topic, costs_more), ()))
    if fact.effective_date:
        actions.insert(
            0,
            f"This takes effect on {fact.effective_date:%d %B %Y}. Anything "
            "you commit to before then is priced at the old figure.",
        )
    return actions

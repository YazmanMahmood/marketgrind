"""The dials the formulas multiply by, and where their values come from.

A coefficient is a number we do not know exactly and will not pretend to. The
share of a transport bill that actually moves with the pump price is not 0.5;
it is somewhere between about 0.45 and 0.70 depending on the route, the lorry
and the driver's wage. So every coefficient is a *pair*, and the gap between
the two is the estimate's honest width. An estimate that came out as a single
number would be a claim about this business that we are in no position to make.

Three rules hold here:

**The defaults live in Python, once.** `DEFAULTS` below is the single source
of truth. The migration that seeds `impact_coefficients` carries a frozen copy
-- as the topic seed migration does, and for the same reason: a migration must
keep working after the code has moved on. `tests/test_impact.py` asserts the
two agree, so the copy cannot drift unnoticed.

**An admin's edit wins.** `load` reads the database first and falls back to
the default. That is what makes the dials tunable without a deployment.

**A missing row is not an error.** A database that has not been seeded, or a
coefficient added in code before its migration has run, still produces an
estimate -- from the default. The estimator must never fail for want of a row.

Every value here is a working assumption, stated as such, with the reasoning
in `description` so the next person tuning it is not guessing at what it meant.
None of them is a measured figure, and the admin editor says so on the page.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import Topic

#: The scope used for a coefficient that is not about any one topic. The
#: table requires a topic, and OTHER is the one that means "everywhere" --
#: `cost_to_revenue` applies whatever the article is about.
GLOBAL = Topic.OTHER

#: Applies to every industry. An empty string rather than NULL, because NULL
#: does not work in a unique index (see the model).
ANY_INDUSTRY = ""


@dataclass(frozen=True)
class Default:
    """One coefficient as the code ships it."""

    topic: Topic
    key: str
    industry: str
    low: float
    high: float
    unit: str
    description: str
    source_note: str


#: Every coefficient the formulas use. Adding one here is enough for it to
#: work; the migration is how it reaches an existing database.
DEFAULTS: tuple[Default, ...] = (
    Default(
        GLOBAL, "cost_to_revenue", ANY_INDUSTRY, 0.80, 0.92, "ratio",
        "The share of monthly revenue that is cost rather than margin. Used to "
        "turn a revenue figure into the cost base every percentage below is "
        "applied to.",
        "A working assumption for a small Pakistani business, kept wide. A user "
        "who gives us an exact revenue figure still only gets an assumed cost "
        "base, which is why the assumptions always say so.",
    ),
    Default(
        Topic.FUEL, "fuel_passthrough", ANY_INDUSTRY, 0.45, 0.70, "ratio",
        "The share of a transport and fuel cost line that actually moves with "
        "the pump price. The rest is drivers, depreciation, tolls, tyres and "
        "maintenance, and none of those change on the day OGRA announces.",
        "Working assumption. Raise it for a business that runs its own lorries "
        "and lower it for one that buys freight on long contracts.",
    ),
    Default(
        Topic.FUEL, "fuel_passthrough", "logistics and transport", 0.60, 0.85, "ratio",
        "As above, for a business whose product *is* the journey. Fuel is a far "
        "larger share of a haulier's cost line than of a factory's.",
        "Working assumption, narrowed for the one industry where the answer is "
        "clearly different.",
    ),
    Default(
        Topic.EXCHANGE_RATE, "fx_passthrough", ANY_INDUSTRY, 0.55, 1.00, "ratio",
        "How much of a rupee move reaches your costs within three months. "
        "Stock already bought, forward cover and fixed-price contracts hold "
        "part of it off; nothing holds all of it off for long.",
        "Working assumption. The top of the range is 1.00 because a business "
        "buying hand to mouth really does feel the whole move.",
    ),
    Default(
        Topic.INTEREST_RATE_SBP, "rate_passthrough", ANY_INDUSTRY, 0.50, 1.00, "ratio",
        "The share of borrowings that reprices with the policy rate. "
        "KIBOR-linked running finance moves at its next reset; fixed-rate and "
        "subsidised facilities do not move at all.",
        "Working assumption. A business whose whole facility is running finance "
        "sits at the top of this range.",
    ),
    Default(
        Topic.IMPORT_DUTY_CUSTOMS, "duty_coverage", ANY_INDUSTRY, 0.15, 0.60, "ratio",
        "The share of what you import that one duty notification plausibly "
        "touches. Wide on purpose: a notification names particular tariff "
        "headings, and if none of them is something you buy, the real answer "
        "is nil.",
        "Working assumption, and the least certain number in this table. The "
        "estimate says so in its assumptions and in its confidence.",
    ),
    Default(
        Topic.TAX_FBR, "tax_absorbed_share", ANY_INDUSTRY, 0.20, 0.60, "ratio",
        "The share of a sales tax rise you end up absorbing rather than passing "
        "on. Charging the full rise is legal and normal; so is keeping the "
        "customer.",
        "Working assumption. A business selling to other businesses on tax "
        "invoices sits at the bottom of this range; one selling to the public "
        "sits nearer the top.",
    ),
    Default(
        Topic.COMMODITY_PRICES, "material_share", ANY_INDUSTRY, 0.15, 0.50, "ratio",
        "The share of your raw-material spend that one named commodity "
        "accounts for. We only use this when the commodity is one you listed in "
        "your profile, so the question is how much of your buying it is, not "
        "whether you buy it at all.",
        "Working assumption. Narrow it per industry once there is a reason to.",
    ),
)

#: (topic, key, industry) -> Default, for lookup.
_BY_SCOPE: dict[tuple[str, str, str], Default] = {
    (item.topic.value, item.key, item.industry): item for item in DEFAULTS
}


@dataclass(frozen=True)
class Coefficient:
    """One dial, as the formulas see it: a low, a high, and where it came from."""

    key: str
    low: float
    high: float
    #: True when an admin has edited this value, so the estimate's audit trail
    #: records that it was not the shipped default.
    edited: bool = False
    description: str = ""

    def as_record(self) -> dict:
        """What gets written into `impact_estimates.coefficients_used`.

        Stored with the estimate so that retuning the dial later does not make
        an old row unexplainable.
        """
        return {"low": self.low, "high": self.high, "edited": self.edited}


class Coefficients:
    """The dials for one estimate, with the industry already resolved.

    Built once per estimate and then asked for keys by the formula. It records
    what it handed out, so the engine can write exactly the values used into
    the audit trail without each formula having to remember to.
    """

    def __init__(self, values: dict[str, Coefficient]) -> None:
        self._values = values
        self._used: dict[str, dict] = {}

    def get(self, key: str, topic: Topic | None = None) -> Coefficient:
        """One dial by key. Falls back to the shipped default, then to 1.0.

        The last fallback exists so that a formula asking for a key nobody ever
        defined produces a visibly useless estimate rather than an exception on
        a user's page.
        """
        found = self._values.get(key)
        if found is None:
            fallback = _default_for(key, topic)
            found = (
                Coefficient(key, fallback.low, fallback.high, False, fallback.description)
                if fallback
                else Coefficient(key, 1.0, 1.0, False, "no default defined")
            )
        self._used[key] = found.as_record()
        return found

    @property
    def used(self) -> dict[str, dict]:
        return dict(self._used)


def _default_for(key: str, topic: Topic | None) -> Default | None:
    for item in DEFAULTS:
        if item.key == key and (topic is None or item.topic == topic):
            return item
    for item in DEFAULTS:
        if item.key == key:
            return item
    return None


def defaults_for(topic: Topic, industry: str = ANY_INDUSTRY) -> dict[str, Coefficient]:
    """The shipped values for one topic, most specific industry first.

    Used directly by the tests and as the fallback when there is no database --
    the formulas are pure functions and must be callable without one.
    """
    values: dict[str, Coefficient] = {}
    for item in DEFAULTS:
        if item.topic not in (topic, GLOBAL):
            continue
        if item.industry not in (ANY_INDUSTRY, (industry or "").strip().lower()):
            continue
        # A row scoped to this industry replaces the catch-all, never the other
        # way round, so iteration order cannot decide the answer.
        if item.industry == ANY_INDUSTRY and item.key in values:
            continue
        values[item.key] = Coefficient(item.key, item.low, item.high, False, item.description)
    return values


def load(db: Session, topic: Topic, industry: str = ANY_INDUSTRY) -> Coefficients:
    """The dials for one estimate: the admin's values where they exist.

    A stored row wins over the default, and a row scoped to this industry wins
    over one that applies to every industry. Anything the database does not
    have falls back to `DEFAULTS`, so an unseeded database still estimates.
    """
    from app.models.impact import ImpactCoefficient

    values = defaults_for(topic, industry)
    wanted_industry = (industry or "").strip().lower()

    rows = db.scalars(
        select(ImpactCoefficient).where(ImpactCoefficient.topic.in_([topic, GLOBAL]))
    ).all()

    # Catch-all rows first, then industry-specific ones on top of them.
    for row in sorted(rows, key=lambda row: row.industry != ANY_INDUSTRY):
        if row.industry not in (ANY_INDUSTRY, wanted_industry):
            continue
        shipped = _BY_SCOPE.get((row.topic.value, row.key, row.industry))
        edited = shipped is None or (
            float(row.value_low) != shipped.low or float(row.value_high) != shipped.high
        )
        values[row.key] = Coefficient(
            key=row.key,
            low=float(row.value_low),
            high=float(row.value_high),
            edited=edited,
            description=row.description or "",
        )

    return Coefficients(values)

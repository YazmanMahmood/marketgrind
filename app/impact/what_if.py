"""What if: the same arithmetic as a real estimate, on a change the reader names.

"If diesel rises 10%, what does it cost me?" is answered by building the
fact the reader described and handing it to the formula that prices real
articles, with their own profile and the same tunable dials. So a what-if
and the estimate on tomorrow's fuel story can never disagree about how a
move reaches the business, and the answer carries the same range, the same
assumptions and the same refusal when the profile cannot support a figure.

Nothing is fetched and nothing is stored. The answer is labelled an
estimate of a hypothetical, not a forecast: the reader chose the change.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.impact import coefficients as dials
from app.impact.formulas import FORMULAS, FactView, Outcome
from app.impact.profile import exposure_of
from app.models.enums import Topic


@dataclass(frozen=True)
class Scenario:
    key: str
    label: str
    topic: Topic
    commodity: str
    unit: str
    #: Countries this scenario means something in. The exchange-rate formula
    #: reads a local-currency-per-dollar rate, which only Pakistan's rupee
    #: floats against among the launched markets; the Gulf currencies are
    #: pegged.
    countries: tuple[str, ...] | None = None


SCENARIOS: tuple[Scenario, ...] = (
    Scenario("diesel", "Diesel price", Topic.FUEL, "diesel", "percent"),
    Scenario("petrol", "Petrol price", Topic.FUEL, "petrol", "percent"),
    Scenario(
        "exchange_rate", "Rupee against the dollar", Topic.EXCHANGE_RATE, "usd_pkr", "percent", ("PK",)
    ),
    Scenario(
        "policy_rate", "Central bank policy rate", Topic.INTEREST_RATE_SBP, "policy_rate",
        "percentage_points",
    ),
)

#: Bounds on a hypothetical. Outside them the formulas' coefficients, which
#: were set for ordinary moves, stop meaning anything.
LIMITS = {"percent": 50.0, "percentage_points": 10.0}


def scenarios_for(country: str | None) -> list[Scenario]:
    code = (country or "").upper()
    return [s for s in SCENARIOS if s.countries is None or code in s.countries]


def run(db: Session, profile, scenario_key: str, change: float, commodity: str | None = None) -> Outcome:
    """Price a hypothetical change against this profile."""
    country = getattr(profile, "country", None)
    if scenario_key == "commodity":
        name = (commodity or "").strip().lower()
        if not name:
            return Outcome.cannot("Choose something you buy.")
        topic, unit = Topic.COMMODITY_PRICES, "percent"
    else:
        found = next((s for s in scenarios_for(country) if s.key == scenario_key), None)
        if found is None:
            return Outcome.cannot("That change cannot be worked out for your market.")
        topic, unit, name = found.topic, found.unit, found.commodity

    limit = LIMITS[unit]
    if abs(change) > limit:
        words = "%" if unit == "percent" else " percentage points"
        return Outcome.cannot(
            f"Try a change of up to {limit:g}{words} either way; beyond that the "
            "coefficients behind these estimates stop meaning anything."
        )

    direction = "up" if change > 0 else "down" if change < 0 else "unchanged"
    fact = FactView(commodity=name, direction=direction, magnitude=abs(change), unit=unit)
    industry = getattr(profile, "industry", "") or ""
    loaded = dials.load(db, topic, industry)
    exposure = exposure_of(profile, loaded)
    outcome = FORMULAS[topic]([fact], exposure, loaded)
    if outcome.estimated:
        outcome.assumptions = [*exposure.assumptions, *outcome.assumptions]
    return outcome

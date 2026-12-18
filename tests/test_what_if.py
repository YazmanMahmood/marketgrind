"""What if (app/impact/what_if.py).

A hypothetical is priced by the same formula as a real estimate, on the
reader's own profile; it is refused where the profile or the market cannot
support it, and out-of-range changes are refused rather than extrapolated.
"""

from __future__ import annotations

from app.impact import what_if
from app.models.user import BusinessProfile


class _NoDials:
    """A session with no stored coefficients: the code's defaults apply."""

    def scalars(self, *_args, **_kwargs):
        from types import SimpleNamespace

        return SimpleNamespace(all=lambda: [])


def _profile(**extra) -> BusinessProfile:
    values = dict(
        industry="logistics", country="PK", currency="PKR", pct_raw_materials=20,
        pct_fuel_transport=40, pct_energy=10, pct_labour=20, pct_other=10,
        pct_imported_materials=10, pct_usd_exposure=15, monthly_revenue=2_000_000,
    )
    values.update(extra)
    return BusinessProfile(**values)


def test_a_diesel_rise_is_priced_as_a_range_with_its_assumptions() -> None:
    outcome = what_if.run(_NoDials(), _profile(), "diesel", 10)
    assert outcome.estimated
    assert 0 < outcome.money.low < outcome.money.high
    assert "Diesel rose 10%" in outcome.explanation
    assert outcome.assumptions


def test_a_fall_is_a_saving() -> None:
    outcome = what_if.run(_NoDials(), _profile(), "diesel", -10)
    assert outcome.estimated and outcome.money.high < 0


def test_the_rupee_scenario_is_offered_only_where_the_rupee_floats() -> None:
    assert "exchange_rate" in [s.key for s in what_if.scenarios_for("PK")]
    assert "exchange_rate" not in [s.key for s in what_if.scenarios_for("AE")]
    refused = what_if.run(_NoDials(), _profile(country="AE", currency="AED"), "exchange_rate", 5)
    assert not refused.estimated


def test_a_change_beyond_the_dials_is_refused_not_extrapolated() -> None:
    refused = what_if.run(_NoDials(), _profile(), "diesel", 80)
    assert not refused.estimated and "up to 50%" in refused.unestimable_reason


def test_without_a_cost_split_the_answer_says_what_is_missing() -> None:
    bare = _profile(pct_fuel_transport=0, pct_raw_materials=0, pct_energy=0, pct_labour=0, pct_other=0)
    outcome = what_if.run(_NoDials(), bare, "diesel", 10)
    assert not outcome.estimated and outcome.unestimable_reason

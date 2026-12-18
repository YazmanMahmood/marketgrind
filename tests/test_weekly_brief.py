"""The weekly brief (app/users/weekly_brief.py).

Gathered, not written: every line comes from a figure or a headline already
shown elsewhere. A shared link works for seven days and then never again,
and the brief goes on Mondays at the reader's own digest hour.
"""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

from app.users import weekly_brief


def _brief(**extra) -> weekly_brief.Brief:
    values = dict(business="Ravi Logistics", week_ending=dt.date(2026, 12, 21), currency="PKR",
                  total_items=12, urgent_count=3)
    values.update(extra)
    return weekly_brief.Brief(**values)


def test_the_email_states_counts_and_a_range_never_a_midpoint() -> None:
    brief = _brief(exposure_low=6200, exposure_high=9600, priced=2)
    brief.items.append(weekly_brief.BriefItem(1, "Diesel up", "Because you buy diesel.", True, "Dawn", None))
    text = "\n".join(weekly_brief.lines(brief))
    assert "12 developments reached you; 3 were urgent." in text
    assert "Rs 6,200 to Rs 9,600 a month" in text
    assert "not financial advice" in text
    assert "1. Diesel up (Dawn)" in text


def test_nothing_priced_says_nothing_about_money() -> None:
    text = "\n".join(weekly_brief.lines(_brief()))
    assert "Rs" not in text


def test_a_share_link_works_for_a_week_and_then_never(monkeypatch) -> None:
    from app.alerts import tokens
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "secret_key", type(get_settings().secret_key)("test-secret"))
    user = SimpleNamespace(id=42)
    issued = dt.datetime(2026, 12, 21, 9, 0, tzinfo=dt.UTC)
    token = tokens.make_token(user.id, weekly_brief.PURPOSE_SHARE, now=issued)
    assert tokens.read_token(token, weekly_brief.PURPOSE_SHARE, weekly_brief.SHARE_MAX_AGE_SECONDS,
                             now=issued + dt.timedelta(days=6)) == 42
    assert tokens.read_token(token, weekly_brief.PURPOSE_SHARE, weekly_brief.SHARE_MAX_AGE_SECONDS,
                             now=issued + dt.timedelta(days=8)) is None
    # Not usable as an unsubscribe link, or anything else.
    assert tokens.read_token(token, tokens.PURPOSE_UNSUBSCRIBE) is None

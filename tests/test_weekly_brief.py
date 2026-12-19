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


class _OneUser:
    def __init__(self, user):
        self.user = user

    def get(self, _model, user_id):
        return self.user if user_id == self.user.id else None


def _sharer(monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "secret_key", type(get_settings().secret_key)("test-secret"))
    return SimpleNamespace(id=42, is_active=True, brief_share_version=0, brief_shared_at=None)


def test_stop_sharing_withdraws_every_link_already_made(monkeypatch) -> None:
    user = _sharer(monkeypatch)
    db = _OneUser(user)
    issued = dt.datetime(2026, 12, 21, 9, 0, tzinfo=dt.UTC)
    first = weekly_brief.share_token(user, now=issued)
    second = weekly_brief.share_token(user, now=issued + dt.timedelta(hours=1))
    later = issued + dt.timedelta(days=1)
    assert weekly_brief.shared_user(db, first, now=later) is user
    assert weekly_brief.shared_user(db, second, now=later) is user

    weekly_brief.stop_sharing(user)
    assert weekly_brief.shared_user(db, first, now=later) is None
    assert weekly_brief.shared_user(db, second, now=later) is None
    assert weekly_brief.shared_until(user, now=later) is None

    fresh = weekly_brief.share_token(user, now=later)
    assert weekly_brief.shared_user(db, fresh, now=later) is user, "sharing again works after stopping"
    assert weekly_brief.shared_user(db, first, now=later) is None, "old links stay withdrawn"


def test_a_link_still_expires_after_seven_days(monkeypatch) -> None:
    user = _sharer(monkeypatch)
    issued = dt.datetime(2026, 12, 21, 9, 0, tzinfo=dt.UTC)
    token = weekly_brief.share_token(user, now=issued)
    assert weekly_brief.shared_user(_OneUser(user), token, now=issued + dt.timedelta(days=8)) is None
    assert weekly_brief.shared_until(user, now=issued + dt.timedelta(days=6)) == issued + dt.timedelta(days=7)
    assert weekly_brief.shared_until(user, now=issued + dt.timedelta(days=8)) is None


def test_a_forged_version_or_an_unversioned_link_is_refused(monkeypatch) -> None:
    from app.alerts import tokens

    user = _sharer(monkeypatch)
    db = _OneUser(user)
    now = dt.datetime(2026, 12, 21, 9, 0, tzinfo=dt.UTC)
    weekly_brief.share_token(user, now=now)
    weekly_brief.stop_sharing(user)
    # A link signed before versions existed, and a hand-edited version claim.
    unversioned = tokens.make_token(user.id, weekly_brief.PURPOSE_SHARE, now=now)
    assert weekly_brief.shared_user(db, unversioned, now=now) is None
    body, _, tag = weekly_brief.share_token(user, now=now).rpartition(".")
    forged_body = tokens._b64(tokens.json.dumps({"iat": int(now.timestamp()), "p": "weekly_brief_share:v9", "uid": 42},
                                               separators=(",", ":"), sort_keys=True).encode())
    assert weekly_brief.shared_user(db, f"{forged_body}.{tag}", now=now) is None
    assert weekly_brief.shared_user(db, "rubbish", now=now) is None


def test_a_deactivated_business_shares_nothing(monkeypatch) -> None:
    user = _sharer(monkeypatch)
    now = dt.datetime(2026, 12, 21, 9, 0, tzinfo=dt.UTC)
    token = weekly_brief.share_token(user, now=now)
    user.is_active = False
    assert weekly_brief.shared_user(_OneUser(user), token, now=now) is None

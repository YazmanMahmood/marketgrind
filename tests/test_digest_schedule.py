"""Digest frequency, sections and quiet hours (app/alerts/schedule.py),
all on the business's own clock."""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

from app.alerts import schedule
from app.models.enums import MatchReason, Urgency

# Saturday 19 December 2026, 03:00 UTC: 08:00 in Karachi, 03:00 in London.
SATURDAY_0300_UTC = dt.datetime(2026, 12, 19, 3, 0, tzinfo=dt.UTC)


def _user(**overrides):
    profile = SimpleNamespace(timezone="Asia/Karachi", country="PK")
    base = dict(id=1, profile=profile, business_owner=None, digest_hour=8, digest_frequency="daily",
                digest_weekday=0, digest_sections=None, quiet_start=None, quiet_end=None)
    base.update(overrides)
    return SimpleNamespace(**base)


def test_a_daily_digest_goes_at_the_hour_on_the_business_clock() -> None:
    assert schedule.digest_due(_user(), SATURDAY_0300_UTC)
    assert not schedule.digest_due(_user(digest_hour=9), SATURDAY_0300_UTC)


def test_a_weekly_digest_goes_only_on_its_weekday() -> None:
    assert schedule.digest_due(_user(digest_frequency="weekly", digest_weekday=5), SATURDAY_0300_UTC)
    assert not schedule.digest_due(_user(digest_frequency="weekly", digest_weekday=0), SATURDAY_0300_UTC)
    assert schedule.window(_user(digest_frequency="weekly")) == dt.timedelta(days=7)


def test_a_team_member_keeps_the_owners_hours() -> None:
    owner = SimpleNamespace(profile=SimpleNamespace(timezone="Asia/Karachi", country="PK"))
    member = _user(profile=None, business_owner=owner)
    assert schedule.digest_due(member, SATURDAY_0300_UTC)


def _item(reason, urgency=Urgency.LOW):
    return SimpleNamespace(reason=reason), SimpleNamespace(effective_urgency=urgency, override_urgency=None, urgency=urgency)


def test_unticked_sections_are_left_out_but_urgent_items_stay(monkeypatch) -> None:
    import app.alerts.send as send

    monkeypatch.setattr(send, "worth_an_immediate", lambda article: article.effective_urgency is Urgency.HIGH)
    user = _user(digest_sections=["companies"])
    assert schedule.keep(user, *_item(MatchReason.COMPANY))
    assert not schedule.keep(user, *_item(MatchReason.CITY))
    assert schedule.keep(user, *_item(MatchReason.CITY, Urgency.HIGH))
    assert schedule.keep(_user(), *_item(MatchReason.CITY)), "no choice means every section"
    assert not schedule.wants_findings(_user(digest_sections=["local"]))


def test_quiet_hours_cross_midnight_on_the_business_clock() -> None:
    late = _user(quiet_start=22, quiet_end=7)
    # 03:00 UTC is 08:00 in Karachi: just outside 22-7.
    assert not schedule.in_quiet_hours(late, SATURDAY_0300_UTC)
    assert schedule.in_quiet_hours(late, SATURDAY_0300_UTC - dt.timedelta(hours=2))
    assert schedule.in_quiet_hours(late, SATURDAY_0300_UTC + dt.timedelta(hours=15))  # 23:00
    day = _user(quiet_start=9, quiet_end=17)
    assert schedule.in_quiet_hours(day, SATURDAY_0300_UTC + dt.timedelta(hours=2))  # 10:00
    assert not schedule.in_quiet_hours(_user(), SATURDAY_0300_UTC)

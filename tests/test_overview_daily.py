"""Today's sparklines: a fortnight of daily counts on the reader's clock.

Quiet days are kept as zeros, because a line that skips them draws a busier
fortnight than the reader had; and the week before this one is totalled for
the trend arrows. Counts only -- nothing here is estimated.
"""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

from app.models.enums import MatchReason, Urgency
from app.users import overview


class _Rows:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows


class _Db:
    def __init__(self, rows):
        self.rows = rows

    def execute(self, *_args, **_kwargs):
        return _Rows(self.rows)


def _pair(days_ago: int, urgent: bool, specific: bool):
    when = dt.datetime.now(dt.UTC) - dt.timedelta(days=days_ago, minutes=1)
    match = SimpleNamespace(
        matched_at=when,
        reason=MatchReason.COMPANY if specific else MatchReason.TOPIC,
    )
    article = SimpleNamespace(effective_urgency=Urgency.HIGH if urgent else Urgency.LOW)
    return match, article


def test_a_fortnight_of_days_with_quiet_ones_kept_and_last_week_totalled() -> None:
    user = SimpleNamespace(id=1, profile=SimpleNamespace(timezone="UTC", country="PK"))
    rows = [_pair(0, True, True), _pair(0, False, False), _pair(9, True, False)]
    out = overview.Overview()
    overview._fill_daily(_Db(rows), user, out)

    assert len(out.daily) == 14
    assert out.daily[-1][0] == dt.datetime.now(dt.UTC).date()
    assert out.daily[-1][1:] == (2, 1, 1)
    assert sum(day[1] for day in out.daily) == 3
    assert out.previous_total == 1 and out.previous_urgent == 1 and out.previous_specific == 0

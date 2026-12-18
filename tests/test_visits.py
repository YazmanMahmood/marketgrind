"""New since your last visit (app/users/visits.py).

The line must not move while the reader is looking at it: within a visit
every request answers the same moment, and only a real gap starts a new
visit. A first visit has no line at all, so nothing is called new.
"""

from __future__ import annotations

import datetime as dt

from app.users import visits

T0 = dt.datetime(2026, 12, 18, 9, 0, tzinfo=dt.UTC)


class _User:
    last_visit_at = None
    previous_visit_at = None


class _Db:
    def commit(self):
        pass


def test_a_first_visit_has_no_line() -> None:
    user = _User()
    assert visits.since(user, T0) is None
    assert visits.record(_Db(), user, T0) is None


def test_the_line_holds_steady_within_a_visit() -> None:
    user = _User()
    visits.record(_Db(), user, T0)
    later = T0 + dt.timedelta(hours=5)
    line = visits.record(_Db(), user, later)
    assert line == T0
    # Twenty minutes of reading later, still the same line.
    assert visits.record(_Db(), user, later + dt.timedelta(minutes=20)) == T0
    assert visits.since(user, later + dt.timedelta(minutes=25)) == T0


def test_a_gap_starts_a_new_visit_whichever_request_lands_first() -> None:
    user = _User()
    visits.record(_Db(), user, T0)
    end_of_first = T0 + dt.timedelta(minutes=10)
    visits.record(_Db(), user, end_of_first)
    back = end_of_first + dt.timedelta(hours=3)
    # Before the new visit is recorded, the line is already the old visit's end...
    assert visits.since(user, back) == end_of_first
    # ...and recording it gives the same answer.
    assert visits.record(_Db(), user, back) == end_of_first


def test_an_item_is_new_only_when_matched_after_the_line() -> None:
    from types import SimpleNamespace

    from app.api.v1 import serialise

    article = SimpleNamespace(
        id=1, display_title="x", effective_summary=None, url="https://e.com/a",
        published_at=T0, fetched_at=T0, effective_topic=None, category=None,
        effective_urgency=None, source=None, facts=[],
    )
    match = SimpleNamespace(
        reason=None, matched_value="", read_at=None, bookmarked_at=None,
        matched_at=T0 + dt.timedelta(hours=1),
    )
    assert serialise.event(article, match, since=T0).is_new is True
    assert serialise.event(article, match, since=T0 + dt.timedelta(hours=2)).is_new is False
    assert serialise.event(article, match, since=None).is_new is False

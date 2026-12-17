"""When a story makes a brief go stale, and how often that may happen."""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

from app.analysis import refresh
from app.models.enums import MatchReason, Urgency
from app.models.user import User

NOW = dt.datetime(2026, 12, 18, 8, 0, tzinfo=dt.UTC)


def _article(urgency: Urgency) -> SimpleNamespace:
    return SimpleNamespace(effective_urgency=urgency)


def test_only_an_urgent_story_about_something_of_theirs_counts() -> None:
    assert refresh.should_invalidate(_article(Urgency.HIGH), MatchReason.COMPANY)
    assert refresh.should_invalidate(_article(Urgency.HIGH), MatchReason.DEPENDENCY)
    assert not refresh.should_invalidate(_article(Urgency.HIGH), MatchReason.TOPIC)
    assert not refresh.should_invalidate(_article(Urgency.HIGH), MatchReason.CITY)
    assert not refresh.should_invalidate(_article(Urgency.MEDIUM), MatchReason.COMPANY)
    assert not refresh.should_invalidate(_article(None), MatchReason.DEPENDENCY)


class Db:
    def __init__(self, users) -> None:
        self.users = {u.id: u for u in users}
        self.committed = 0

    def get(self, model, id):
        return self.users.get(id)

    def commit(self) -> None:
        self.committed += 1


def test_both_briefs_are_forgotten_once_and_then_not_again_for_six_hours(monkeypatch) -> None:
    from app.analysis import llm

    dropped: list[tuple[int, str]] = []
    monkeypatch.setattr(llm, "invalidate", lambda db, user_id, task=None: dropped.append((user_id, task)) or 1)
    user = User(id=7, email="o@x", full_name="O", password_hash="x")
    db = Db([user])

    assert refresh.invalidate_for(db, [7], NOW) == 1
    assert sorted(dropped) == [(7, "competitive_analysis"), (7, "market_analysis")]
    assert user.briefs_invalidated_at == NOW and db.committed == 1

    dropped.clear()
    assert refresh.invalidate_for(db, [7], NOW + dt.timedelta(hours=5, minutes=59)) == 0
    assert dropped == [] and user.briefs_invalidated_at == NOW

    assert refresh.invalidate_for(db, [7], NOW + dt.timedelta(hours=6)) == 1
    assert len(dropped) == 2 and user.briefs_invalidated_at == NOW + dt.timedelta(hours=6)


def test_an_unknown_reader_is_skipped_quietly(monkeypatch) -> None:
    from app.analysis import llm

    monkeypatch.setattr(llm, "invalidate", lambda *a, **k: 1)
    assert refresh.invalidate_for(Db([]), [99], NOW) == 0


def test_the_matcher_calls_it_once_per_pass_after_the_loop() -> None:
    """The hook's shape, read from the source: one call, after the loop,
    with the readers collected -- not one call per match."""
    import inspect

    from app.alerts import matching

    source = inspect.getsource(matching.run_matching)
    assert source.count("refresh.invalidate_for(") == 1
    assert source.index("refresh.should_invalidate(") < source.index("refresh.invalidate_for(")
    assert "stats.briefs_invalidated" in source

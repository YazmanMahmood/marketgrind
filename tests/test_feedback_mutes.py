"""Relevance feedback and mutes (app/users/relevance.py).

The rules: a verdict is a count, never training; a rule is turned down only
after enough of the reader's own answers; a mute keeps new items out of
matching; nothing is deleted by undo or reset.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.alerts import matching
from app.models.enums import MatchReason, Topic
from app.users import relevance


def test_a_rule_is_turned_down_only_after_enough_answers() -> None:
    few = relevance.RuleWeight(MatchReason.CITY, useful=0, not_relevant=4)
    assert not few.turned_down, "four answers are not enough to switch a rule off"
    many = relevance.RuleWeight(MatchReason.CITY, useful=0, not_relevant=5)
    assert many.turned_down
    mixed = relevance.RuleWeight(MatchReason.CITY, useful=3, not_relevant=7)
    assert mixed.weight == pytest.approx(4 / 12)
    assert not mixed.turned_down, "a rule that is sometimes useful stays on"


def test_the_weight_starts_neutral() -> None:
    assert relevance.RuleWeight(MatchReason.TOPIC, 0, 0).weight == 0.5


def _article(topic=Topic.FUEL, source_id=7):
    return SimpleNamespace(effective_topic=topic, source_id=source_id, id=1)


def test_a_muted_topic_source_or_company_is_not_matched(monkeypatch) -> None:
    interests = matching.UserInterests(user_id=1, topics={Topic.FUEL.value})
    monkeypatch.setattr(matching, "_reason_for", lambda *a, **k: (MatchReason.TOPIC, "fuel"))
    assert matching.reason_for(_article(), interests, set(), set()) == (MatchReason.TOPIC, "fuel")

    interests.mutes = relevance.Mutes(topics={Topic.FUEL.name})
    assert matching.reason_for(_article(), interests, set(), set()) is None

    interests.mutes = relevance.Mutes(sources={7})
    assert matching.reason_for(_article(), interests, set(), set()) is None

    interests.mutes = relevance.Mutes(companies={"lucky cement": "Lucky Cement"})
    assert matching.reason_for(_article(), interests, {"lucky cement"}, set()) is None
    assert matching.reason_for(_article(), interests, {"other co"}, set()) is not None


def test_a_turned_down_rule_stops_matching_but_others_still_do(monkeypatch) -> None:
    interests = matching.UserInterests(user_id=1, turned_down=frozenset({MatchReason.CITY}))
    monkeypatch.setattr(matching, "_reason_for", lambda *a, **k: (MatchReason.CITY, "lahore"))
    assert matching.reason_for(_article(), interests, set(), set()) is None
    monkeypatch.setattr(matching, "_reason_for", lambda *a, **k: (MatchReason.COMPANY, "Lucky Cement"))
    assert matching.reason_for(_article(), interests, set(), set()) == (MatchReason.COMPANY, "Lucky Cement")


class _Db:
    def __init__(self, existing=None, rows=None):
        self.existing, self.rows, self.added, self.committed = existing, rows or [], [], 0

    def scalar(self, _query):
        return self.existing

    def scalars(self, _query):
        return self.rows

    def add(self, row):
        self.added.append(row)

    def get(self, _model, _id):
        return self.existing

    def commit(self):
        self.committed += 1


def test_a_topic_mute_is_kept_by_the_name_the_columns_store() -> None:
    db = _Db()
    row = relevance.mute(db, SimpleNamespace(id=1), "topic", Topic.FUEL.value, "Fuel")
    assert row.value == Topic.FUEL.name and row.label == "Fuel"
    with pytest.raises(ValueError):
        relevance.mute(_Db(), SimpleNamespace(id=1), "topic", "not-a-topic", "x")
    with pytest.raises(ValueError):
        relevance.mute(_Db(), SimpleNamespace(id=1), "source", "dawn", "Dawn")


def test_undo_keeps_the_row_and_only_the_owner_can_undo() -> None:
    row = SimpleNamespace(id=3, user_id=1, undone_at=None)
    assert relevance.undo(_Db(existing=row), SimpleNamespace(id=2), 3) is False
    assert row.undone_at is None
    assert relevance.undo(_Db(existing=row), SimpleNamespace(id=1), 3) is True
    assert row.undone_at is not None


def test_only_known_verdicts_are_stored() -> None:
    match = SimpleNamespace(feedback=None, feedback_at=None)
    assert relevance.set_feedback(_Db(), match, "useful") == "useful" and match.feedback_at is not None
    assert relevance.set_feedback(_Db(), match, None) is None and match.feedback_at is None
    with pytest.raises(ValueError):
        relevance.set_feedback(_Db(), match, "love it")

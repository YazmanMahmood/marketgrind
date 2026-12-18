"""Company alerts say what the company is to the reader (app/users/relationships.py)."""

from __future__ import annotations

from types import SimpleNamespace

from app.models.enums import MatchReason
from app.users import relationships
from app.users.feed import explain_match


def _match(value="Lucky Cement"):
    return SimpleNamespace(reason=MatchReason.COMPANY, matched_value=value, user_id=1)


def test_each_relationship_has_its_own_words(monkeypatch) -> None:
    for kind, expected in (
        ("supplier", "it names Lucky Cement, your supplier"),
        ("customer", "it names Lucky Cement, your customer"),
        ("competitor", "it names Lucky Cement, a competitor you watch"),
        (None, "you track Lucky Cement"),
        ("other", "you track Lucky Cement"),
    ):
        monkeypatch.setattr(relationships, "relationship_of", lambda match, kind=kind: kind)
        assert explain_match(_match()) == expected


def test_a_detached_match_falls_back_to_the_plain_words() -> None:
    assert relationships.relationship_of(_match()) is None
    assert explain_match(_match()) == "you track Lucky Cement"


class _Db:
    def __init__(self):
        self.info, self.calls = {}, 0

    def execute(self, _query):
        self.calls += 1
        return SimpleNamespace(all=lambda: [("Lucky Cement Ltd", SimpleNamespace(value="supplier"))])


def test_one_lookup_per_reader_per_session() -> None:
    db = _Db()
    first = relationships.relationships_for(db, 1)
    relationships.relationships_for(db, 1)
    assert db.calls == 1
    assert "supplier" in first.values()

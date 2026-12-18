"""Saved searches: only the feed's own filters are kept, and a name is unique."""

from __future__ import annotations

from types import SimpleNamespace

from app.api.v1 import schemas
from app.api.v1.router import save_search


class _Db:
    def __init__(self, existing=None):
        self.existing, self.added = existing, []

    def scalar(self, _query):
        return self.existing if self.existing is not None or not self.added else None

    def add(self, row):
        row.id = 5
        self.added.append(row)

    def commit(self):
        pass


def test_only_the_feeds_filters_are_kept() -> None:
    db = _Db()
    db.scalar = lambda _q: None if not db.added else 0
    out = save_search(
        schemas.SavedSearchIn(name=" Cement ", query="cement", filters={"topic": "fuel", "evil": "x", "unread": "1"}),
        SimpleNamespace(id=1), db,
    )
    assert out.name == "Cement" and out.filters == {"topic": "fuel", "unread": "1"}


def test_saving_under_a_used_name_replaces_it() -> None:
    row = SimpleNamespace(id=3, name="Cement", query="old", filters={})
    out = save_search(schemas.SavedSearchIn(name="Cement", query="new"), SimpleNamespace(id=1), _Db(existing=row))
    assert out.id == 3 and row.query == "new"

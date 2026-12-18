"""Notes, tags and sharing (app/users/notes.py)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.users import notes


def test_tags_are_cleaned_deduplicated_and_capped() -> None:
    assert notes.clean_tags(["Supplier ", "supplier", "  follow   up", ""]) == ["supplier", "follow up"]
    assert len(notes.clean_tags([f"t{i}" for i in range(30)])) == notes.MAX_TAGS


class _Db:
    def __init__(self):
        self.added, self.committed = [], 0

    def add(self, row):
        row.id = 1
        self.added.append(row)

    def commit(self):
        self.committed += 1

    def get(self, _model, _id):
        return SimpleNamespace(display_title="Diesel up Rs5", name="Lucky Cement")


OWNER = SimpleNamespace(id=1, email="owner@example.com", full_name="Owner")
MEMBER = SimpleNamespace(id=2, email="member@example.com", full_name=None)
STRANGER_ID = 99


def test_a_share_reaches_only_a_teammate_and_carries_the_comment(monkeypatch) -> None:
    monkeypatch.setattr(notes, "teammates", lambda db, business, person: [MEMBER])
    sent = []
    db = _Db()
    row = notes.share(db, OWNER, OWNER, 2, "Worth a look", article_id=7,
                      send=lambda db, to, subject, lines, link: sent.append((to.id, subject, lines, link)))
    assert row.to_id == 2 and row.from_email == "owner@example.com" and row.comment == "Worth a look"
    assert sent == [(2, "Shared with you: Diesel up Rs5", ["Owner shared this with you: Diesel up Rs5.", "“Worth a look”"], "/feed/7")]
    with pytest.raises(LookupError):
        notes.share(_Db(), OWNER, OWNER, STRANGER_ID, "", article_id=7)


def test_a_share_is_one_item_or_one_company() -> None:
    with pytest.raises(ValueError):
        notes.share(_Db(), OWNER, OWNER, 2, "", article_id=None, company_id=None)
    with pytest.raises(ValueError):
        notes.share(_Db(), OWNER, OWNER, 2, "", article_id=1, company_id=1)


def test_only_the_recipient_marks_a_share_read() -> None:
    row = SimpleNamespace(to_id=2, read_at=None)
    db = _Db()
    db.get = lambda model, share_id: row
    assert notes.mark_read(db, OWNER, 5) is False and row.read_at is None
    assert notes.mark_read(db, MEMBER, 5) is True and row.read_at is not None

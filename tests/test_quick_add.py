"""Adding companies from a website or a CSV (app/competitors/quick_add.py)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.competitors import quick_add
from app.models.enums import CompanyRelationship


def test_the_name_is_the_one_the_site_gives_itself() -> None:
    assert quick_add.name_from_page('<meta property="og:site_name" content="Lucky Cement">') == "Lucky Cement"
    assert quick_add.name_from_page('<meta content="Maple Leaf" name="application-name">') == "Maple Leaf"
    assert quick_add.name_from_page("<title>Home | Fauji Cement Company</title>") == "Fauji Cement Company"
    assert quick_add.name_from_page("<title>Bestway Cement – Building Pakistan</title>") == "Bestway Cement"
    assert quick_add.name_from_page("<p>no name here</p>") is None


class _Client:
    def __init__(self, page):
        self.page, self.asked = page, []

    def get(self, url):
        self.asked.append(url)
        return self.page

    def close(self):
        pass


def test_a_private_address_is_refused_before_any_request() -> None:
    client = _Client(None)
    for url in ("http://127.0.0.1/admin", "http://localhost:8000", "file:///etc/passwd", "http://10.0.0.5"):
        with pytest.raises(ValueError):
            quick_add.from_url(None, SimpleNamespace(id=1), url, CompanyRelationship.COMPETITOR, client)
    assert client.asked == []


def test_a_page_that_names_nothing_or_refuses_us_is_not_guessed(monkeypatch) -> None:
    import app.users.companies as companies

    monkeypatch.setattr(companies, "watch", lambda *a: pytest.fail("watched a guessed name"))
    page = SimpleNamespace(ok=True, content=b"<p>hello</p>", disallowed=False)
    with pytest.raises(ValueError, match="does not say"):
        quick_add.from_url(None, SimpleNamespace(id=1), "example.com", CompanyRelationship.COMPETITOR, _Client(page))
    blocked = SimpleNamespace(ok=False, content=None, disallowed=True)
    with pytest.raises(ValueError, match="asks not to be read"):
        quick_add.from_url(None, SimpleNamespace(id=1), "example.com", CompanyRelationship.COMPETITOR, _Client(blocked))


def test_a_named_site_is_watched_with_its_website(monkeypatch) -> None:
    import app.users.companies as companies

    made = SimpleNamespace(name="Lucky Cement", website=None)
    monkeypatch.setattr(companies, "watch", lambda db, user, name, rel: made if name == "Lucky Cement" else None)
    page = SimpleNamespace(ok=True, content=b'<meta property="og:site_name" content="Lucky Cement">', disallowed=False)
    db = SimpleNamespace(commit=lambda: None)
    client = _Client(page)
    assert quick_add.from_url(db, SimpleNamespace(id=1), "www.lucky-cement.com/about", CompanyRelationship.SUPPLIER, client) is made
    assert client.asked == ["https://www.lucky-cement.com/about"]
    assert made.website == "https://www.lucky-cement.com"


class _Db:
    def __init__(self, held=()):
        self.held = list(held)

    def scalars(self, _query):
        return self.held

    def scalar(self, _query):
        return SimpleNamespace(name="Existing Co", website=None)

    def commit(self):
        pass


def test_a_csv_adds_skips_with_reasons_and_keeps_existing_relationships(monkeypatch) -> None:
    import app.users.companies as companies

    watched = []

    def watch(db, user, name, relationship):
        watched.append((name, relationship))
        return SimpleNamespace(name=name, website=None)

    monkeypatch.setattr(companies, "watch", watch)
    text = "﻿Name,Website,Relationship\nLucky Cement,lucky-cement.com,supplier\n,,\nBad Co,,partner\nExisting Co,,\n"
    result = quick_add.import_csv(_Db(held=["existing"]), SimpleNamespace(id=1), text)
    assert result.added == ["Lucky Cement"]
    assert result.updated == ["Existing Co"]
    assert result.skipped == [(4, "unknown relationship “partner”")]
    assert watched == [("Lucky Cement", CompanyRelationship.SUPPLIER)], "an existing company kept its relationship"


def test_a_csv_without_a_header_reads_columns_in_order(monkeypatch) -> None:
    import app.users.companies as companies

    monkeypatch.setattr(companies, "watch", lambda db, user, name, rel: SimpleNamespace(name=name, website=None))
    result = quick_add.import_csv(_Db(), SimpleNamespace(id=1), "Maple Leaf Cement\nFauji Cement,,customer\n")
    assert result.added == ["Maple Leaf Cement", "Fauji Cement"]

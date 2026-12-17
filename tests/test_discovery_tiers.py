"""Competitor suggestions in the reader's own tier, and homepages for the
companies they named.

The first account driven through onboarding, a mill with under 250 people
in Faisalabad, was handed Nishat, Gul Ahmed and Sapphire: market leaders,
however clearly the prompt asked for peers. And the two companies it
typed had no website, so nothing downstream had anywhere to read.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.competitors import discovery
from app.models.enums import CompetitorScale, WatchStatus
from app.models.user import BusinessProfile, TrackedCompany, User


def _user() -> User:
    person = User(id=7, email="owner@chenab.pk", full_name="Saima", password_hash="x")
    person.profile = BusinessProfile(user_id=7, industry="textile", primary_city="Faisalabad")
    return person


def _suggestion(name: str, scale: str) -> dict:
    return {
        "name": name, "sector": "textile", "type": "direct", "scale": scale,
        "relationship": "competitor", "reason": "Same sector and city.", "website": "",
    }


class ScriptedClient:
    """Answers each call with the next scripted reply, and remembers the asks."""

    def __init__(self, *replies: dict) -> None:
        self.replies = list(replies)
        self.asks: list[str] = []

    def complete(self, **kwargs):
        self.asks.append(kwargs["system"])
        data = self.replies.pop(0)
        return SimpleNamespace(ok=True, data=data, log_rows=lambda *a, **k: [])


class Db:
    def __init__(self, rows=()):
        self.rows = list(rows)
        self.committed = False

    def add_all(self, rows):
        return None

    def scalars(self, _stmt):
        return iter(self.rows)

    def commit(self):
        self.committed = True


# -- tiers ---------------------------------------------------------------------


def test_peers_lead_and_market_leaders_are_capped() -> None:
    items = [
        discovery.Suggestion(name=n, scale=s) for n, s in [
            ("Nishat", CompetitorScale.MAJOR), ("Gul Ahmed", CompetitorScale.MAJOR),
            ("Sapphire", CompetitorScale.MAJOR), ("Chenab Weaving", CompetitorScale.PEER),
            ("Unknown Co", CompetitorScale.UNKNOWN), ("Crescent Weavers", CompetitorScale.PEER),
        ]
    ]
    ranked = discovery.rank_tiers(items)
    assert [item.name for item in ranked] == [
        "Chenab Weaving", "Crescent Weavers", "Unknown Co", "Nishat", "Gul Ahmed",
    ], "peers first, unknowns between, at most two leaders, last"


def test_a_first_answer_short_of_peers_is_followed_by_a_peers_only_ask(monkeypatch) -> None:
    """Three leaders and one peer is what the model gave the mill. The
    second ask is for peers alone, and what it returns is a peer whatever
    the field says."""
    monkeypatch.setattr(discovery, "_known_names", lambda db, user: set())
    client = ScriptedClient(
        {"suggestions": [
            _suggestion("Nishat", "major"), _suggestion("Gul Ahmed", "major"),
            _suggestion("Sapphire", "major"), _suggestion("Al-Karam", "peer"),
        ]},
        {"suggestions": [
            _suggestion("Crescent Weavers", "major"), _suggestion("Al-Karam", "peer"),
            _suggestion("Sitara Weaving", "peer"),
        ]},
    )
    found = discovery.propose(Db(), _user(), client=client)

    assert len(client.asks) == 2
    assert "Peers only" in client.asks[1]
    names = [item.name for item in found]
    assert names[:3] == ["Al-Karam", "Crescent Weavers", "Sitara Weaving"], names
    assert names.count("Al-Karam") == 1, "the second answer does not duplicate the first"
    assert sum(1 for item in found if item.scale is CompetitorScale.MAJOR) <= discovery.MAX_MAJORS
    crescent = next(item for item in found if item.name == "Crescent Weavers")
    assert crescent.scale is CompetitorScale.PEER, "asked for peers, so a peer"


def test_an_answer_with_enough_peers_is_not_asked_again(monkeypatch) -> None:
    monkeypatch.setattr(discovery, "_known_names", lambda db, user: set())
    client = ScriptedClient({"suggestions": [
        _suggestion("A Weavers", "peer"), _suggestion("B Weavers", "peer"),
        _suggestion("C Weavers", "peer"), _suggestion("Nishat", "major"),
    ]})
    found = discovery.propose(Db(), _user(), client=client)
    assert len(client.asks) == 1
    assert [item.name for item in found][-1] == "Nishat"


# -- websites -------------------------------------------------------------------


def _typed(name: str, key: str) -> TrackedCompany:
    return TrackedCompany(
        user_id=7, name=name, normalized_name=key, status=WatchStatus.CONFIRMED, enabled=True,
    )


def test_a_named_company_gets_its_homepage_only_once_it_answers(monkeypatch) -> None:
    kohinoor = _typed("Kohinoor Mills", "kohinoor mills")
    sapphire = _typed("Sapphire Fibres", "sapphire fibres")
    db = Db([kohinoor, sapphire])
    client = ScriptedClient({"sites": [
        {"name": "Kohinoor Mills", "website": "https://www.kohinoormills.com"},
        {"name": "Sapphire Fibres", "website": "https://www.sapphire-fibres.example"},
    ]})
    fetched: list[str] = []

    def names(url: str, names: list[str]) -> bool:
        fetched.append(url)
        assert names and names[0], "the company's name is what the page is checked for"
        return "kohinoor" in url

    monkeypatch.setattr(discovery, "site_names", names)
    filled = discovery.find_websites(db, _user(), client=client)

    assert filled == 1
    assert kohinoor.website == "https://www.kohinoormills.com"
    assert sapphire.website is None, "a site that does not answer is not stored"
    assert len(fetched) == 2
    assert db.committed


def test_a_guessed_domain_shape_is_thrown_out_before_fetching(monkeypatch) -> None:
    row = _typed("Kohinoor Mills", "kohinoor mills")
    client = ScriptedClient({"sites": [{"name": "Kohinoor Mills", "website": "kohinoor mills dot com"}]})
    monkeypatch.setattr(discovery, "site_names", lambda url, names: pytest.fail("must not fetch"))
    assert discovery.find_websites(Db([row]), _user(), client=client) == 0
    assert row.website is None


def test_nothing_is_asked_when_every_named_company_has_a_site() -> None:
    client = ScriptedClient()
    assert discovery.find_websites(Db([]), _user(), client=client) == 0
    assert client.asks == []

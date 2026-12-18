"""Teams (app/users/teams.py and the person/business split in app/api/v1/deps.py).

The rule that matters most: a member reads and edits the owner's business,
but everything about a person -- password, sessions, email settings,
deleting the account -- is only ever their own. A member must never be able
to change the owner's password or delete the owner's account, so the routes
that do those things are held here to the person dependency by name.
"""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

import pytest

from app.api.v1 import deps
from app.users import teams

NOW = dt.datetime(2026, 12, 19, 9, 0, tzinfo=dt.UTC)


def _routes_and_deps():
    from app.api.v1.router import router

    out: dict[str, list] = {}

    def calls(dependant) -> list:
        found = [dependant.call]
        for sub in dependant.dependencies:
            found.extend(calls(sub))
        return found

    def walk(routes, prefix=""):
        for route in routes:
            inner = getattr(route, "original_router", None)
            if inner is not None:
                walk(inner.routes, prefix + getattr(route.include_context, "prefix", ""))
                continue
            dependant = getattr(route, "dependant", None)
            if dependant is not None:
                out[prefix + route.path] = calls(dependant)

    walk(router.routes)
    return out


PERSONAL = (
    "/settings/password",
    "/settings/account/delete",
    "/settings/sessions/end-others",
    "/settings/email",
    "/visits",
    "/me",
    "/team/join/{token}",
    "/team/leave",
    "/telegram",
    "/telegram/connect",
    "/telegram/disconnect",
    "/push",
    "/push/subscribe",
    "/push/unsubscribe",
)


@pytest.mark.parametrize("path", PERSONAL)
def test_what_is_a_persons_own_never_resolves_to_the_business(path) -> None:
    found = _routes_and_deps()
    path = "/api/v1" + path
    assert path in found, path
    assert deps.require_person in found[path], path
    assert deps.require_api_user not in found[path], f"{path} would act on the owner's account"


def test_a_member_reads_the_owners_business_and_stays_themselves() -> None:
    owner = SimpleNamespace(id=1, is_active=True, business_owner_id=None, business_owner=None)
    member = SimpleNamespace(id=2, is_active=True, business_owner_id=1, business_owner=owner)
    request = SimpleNamespace(state=SimpleNamespace())
    assert deps.require_api_user(request, member) is owner
    assert deps.person_of(request, owner) is member
    alone = SimpleNamespace(id=3, is_active=True, business_owner_id=None, business_owner=None)
    assert deps.require_api_user(SimpleNamespace(state=SimpleNamespace()), alone) is alone


def test_a_deactivated_owner_leaves_the_member_on_their_own() -> None:
    owner = SimpleNamespace(id=1, is_active=False, business_owner_id=None, business_owner=None)
    member = SimpleNamespace(id=2, is_active=True, business_owner_id=1, business_owner=owner)
    assert teams.business_of(member) is member


class _Db:
    def __init__(self, invite=None, owner=None):
        self.invite, self.owner, self.added = invite, owner, []

    def scalar(self, _query):
        return self.invite

    def get(self, _model, _id):
        return self.owner

    def add(self, row):
        self.added.append(row)

    def commit(self):
        pass


def test_an_invitation_works_once_for_its_address_until_it_expires(monkeypatch) -> None:
    monkeypatch.setattr(teams, "members_of", lambda db, user: [])
    owner = SimpleNamespace(id=1, email="owner@example.com", is_active=True, company_name="Ravi")
    invite = SimpleNamespace(owner_id=1, email="sana@example.com", accepted_at=None,
                             expires_at=NOW + dt.timedelta(days=7), accepted_by=None)
    person = SimpleNamespace(id=2, email="Sana@Example.com", business_owner_id=None, team_role=None)

    wrong = SimpleNamespace(id=3, email="other@example.com", business_owner_id=None, team_role=None)
    with pytest.raises(ValueError, match="different email"):
        teams.accept(_Db(invite, owner), wrong, "t", now=NOW)

    assert teams.accept(_Db(invite, owner), person, "t", now=NOW) is owner
    assert person.business_owner_id == 1 and person.team_role == "member"
    with pytest.raises(ValueError, match="already been used"):
        teams.accept(_Db(invite, owner), person, "t", now=NOW)

    stale = SimpleNamespace(owner_id=1, email="sana@example.com", accepted_at=None,
                            expires_at=NOW - dt.timedelta(seconds=1), accepted_by=None)
    with pytest.raises(ValueError, match="expired"):
        teams.accept(_Db(stale, owner), person, "t", now=NOW)


def test_only_the_owner_invites(monkeypatch) -> None:
    member = SimpleNamespace(id=2, email="m@example.com", business_owner_id=1)
    with pytest.raises(PermissionError):
        teams.invite(_Db(), member, "x@example.com")


def test_the_token_is_stored_only_as_a_hash(monkeypatch) -> None:
    monkeypatch.setattr(teams, "members_of", lambda db, user: [])
    owner = SimpleNamespace(id=1, email="owner@example.com", business_owner_id=None)
    db = _Db()
    row, token = teams.invite(db, owner, "sana@example.com", now=NOW)
    assert token not in row.token_hash and len(row.token_hash) == 64
    assert row.expires_at == NOW + dt.timedelta(days=7)


def test_a_members_digest_reads_the_owners_matches_not_the_owners_sent_flags(monkeypatch) -> None:
    from app.alerts import send

    member = SimpleNamespace(id=2, business_owner_id=1)
    monkeypatch.setattr(send, "member_matches", lambda db, owner_id, **_: [("m", SimpleNamespace(id=9))])
    monkeypatch.setattr(send, "unsent_matches", lambda *a, **k: pytest.fail("used the owner's notified flags"))
    monkeypatch.setattr(send, "already_sent", lambda db, user_id, article_id: False)
    monkeypatch.setattr(send, "recent_findings", lambda db, user_id, **_: [])
    pairs, _ = send.compose_digest(None, member)
    assert len(pairs) == 1

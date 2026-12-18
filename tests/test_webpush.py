"""Browser notifications (app/alerts/webpush.py): off without keys; a gone
endpoint is dropped. No request leaves this suite."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from app.alerts import webpush
from app.config import get_settings


def test_without_keys_nothing_is_offered_or_sent(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "vapid_public_key", "")
    monkeypatch.setattr(get_settings(), "vapid_private_key", SecretStr(""))
    monkeypatch.setattr(webpush, "subscriptions", lambda *a: pytest.fail("looked up browsers while off"))
    assert webpush.configured() is False
    assert webpush.public_key() is None
    assert webpush.send_to(None, SimpleNamespace(id=1), "S", "T") is False


class _Gone(Exception):
    def __init__(self, status):
        super().__init__("gone")
        self.response = SimpleNamespace(status_code=status)


class _Db:
    def __init__(self):
        self.deleted = []

    def delete(self, row):
        self.deleted.append(row)

    def commit(self):
        pass


def test_a_gone_endpoint_is_deleted_and_a_live_one_is_sent(monkeypatch) -> None:
    calls = []

    def fake_webpush(subscription_info, data, **_kwargs):
        calls.append(subscription_info["endpoint"])
        if subscription_info["endpoint"].endswith("gone"):
            raise _Gone(410)

    monkeypatch.setattr(get_settings(), "vapid_public_key", "BPublic")
    monkeypatch.setattr(get_settings(), "vapid_private_key", SecretStr("private-key-value"))
    monkeypatch.setattr(webpush, "_library", lambda: (fake_webpush, _Gone))
    gone = SimpleNamespace(endpoint="https://push.example/gone", p256dh="k", auth="a")
    live = SimpleNamespace(endpoint="https://push.example/live", p256dh="k", auth="a")
    monkeypatch.setattr(webpush, "subscriptions", lambda db, user: [gone, live])
    db = _Db()
    assert webpush.send_to(db, SimpleNamespace(id=1), "Diesel up", "Rs5 a litre", "/feed/9") is True
    assert calls == [gone.endpoint, live.endpoint]
    assert db.deleted == [gone]


def test_only_a_real_subscription_is_stored() -> None:
    with pytest.raises(ValueError):
        webpush.subscribe(None, SimpleNamespace(id=1), "http://insecure.example", "k", "a")
    with pytest.raises(ValueError):
        webpush.subscribe(None, SimpleNamespace(id=1), "https://push.example/x", "", "")

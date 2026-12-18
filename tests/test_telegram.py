"""Telegram (app/alerts/telegram.py): off without a token, linked by a code.

No request leaves this suite: a fake client records what would be sent.
"""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from app.alerts import telegram
from app.config import get_settings

NOW = dt.datetime(2026, 12, 19, 9, 0, tzinfo=dt.UTC)


class _Client:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def post(self, url, json):
        self.calls.append((url, json))
        return SimpleNamespace(json=lambda: self.answer)

    def close(self):
        pass


@pytest.fixture
def token(monkeypatch):
    monkeypatch.setattr(get_settings(), "telegram_bot_token", SecretStr("123:abcdefgh"))


def test_without_a_token_nothing_is_called_and_nothing_is_sent(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "telegram_bot_token", SecretStr(""))
    client = _Client({"ok": True})
    user = SimpleNamespace(telegram_chat_id=99)
    assert telegram.configured() is False
    assert telegram.send_to(None, user, "Subject", "Text", client) is False
    assert telegram.poll_links(None, client) == 0
    assert client.calls == []


def test_an_alert_goes_to_a_connected_chat_only(token) -> None:
    client = _Client({"ok": True, "result": {}})
    assert telegram.send_to(None, SimpleNamespace(telegram_chat_id=None), "S", "T", client) is False
    assert telegram.send_to(None, SimpleNamespace(telegram_chat_id=99), "Diesel up", "Rs5 a litre.", client) is True
    url, body = client.calls[0]
    assert url.endswith("/sendMessage") and body["chat_id"] == 99
    assert body["text"].startswith("Diesel up\n\nRs5 a litre.")


class _LinkDb:
    def __init__(self, user):
        self.user, self.committed = user, False

    def scalar(self, _query):
        return self.user

    def commit(self):
        self.committed = True


def test_a_start_message_with_a_live_code_links_the_chat() -> None:
    user = SimpleNamespace(telegram_link_code="AB12CD34", telegram_link_expires_at=NOW + dt.timedelta(minutes=30),
                           telegram_chat_id=None)
    db = _LinkDb(user)
    linked = telegram.apply_updates(db, [{"update_id": 1, "message": {"text": "/start ab12cd34", "chat": {"id": 555}}}], now=NOW)
    assert linked == 1 and user.telegram_chat_id == 555 and user.telegram_link_code is None


def test_an_expired_code_or_a_bare_start_links_nothing() -> None:
    user = SimpleNamespace(telegram_link_code="AB12CD34", telegram_link_expires_at=NOW - dt.timedelta(seconds=1),
                           telegram_chat_id=None)
    db = _LinkDb(user)
    updates = [
        {"update_id": 1, "message": {"text": "/start AB12CD34", "chat": {"id": 555}}},
        {"update_id": 2, "message": {"text": "/start", "chat": {"id": 556}}},
        {"update_id": 3, "message": {"text": "hello", "chat": {"id": 557}}},
    ]
    assert telegram.apply_updates(db, updates, now=NOW) == 0
    assert user.telegram_chat_id is None

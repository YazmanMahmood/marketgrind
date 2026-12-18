"""Urgent alerts by Telegram, for readers who connect it. Off without a token.

Nothing here runs until `TELEGRAM_BOT_TOKEN` is set: no request is made, the
settings card says the channel is not available on this installation, and
`send_to` returns False. With a token:

- A reader asks to connect and is given a one-time code that lasts an hour,
  and a link to the bot (`TELEGRAM_BOT_USERNAME`). They send the bot
  `/start CODE`; a worker job reads the bot's updates (`getUpdates`, polled,
  so no public webhook is needed) and stores their chat id. A bot can only
  message somebody who has started it, which is exactly this step.
- Urgent alerts and the alerts from `app/alerts/outbound.py` are then also
  sent to that chat as plain text, with the same words as the email.
- A reader disconnects from settings; the chat id is forgotten.

The Bot API's own terms and limits could not be read from this machine on
18 December 2026 (core.telegram.org unreachable); sending is kept to one
message per alert, well under the commonly cited 30 a second.
"""

from __future__ import annotations

import datetime as dt
import secrets

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.logging import get_logger

log = get_logger("alerts")

API = "https://api.telegram.org"
CODE_LIFETIME = dt.timedelta(hours=1)
#: Telegram allows 4096 characters a message; keep well inside it.
MAX_TEXT = 3500


def configured() -> bool:
    return bool(get_settings().telegram_bot_token.get_secret_value())


def bot_link() -> str | None:
    name = get_settings().telegram_bot_username.strip().lstrip("@")
    return f"https://t.me/{name}" if name else None


def _call(method: str, payload: dict, client: httpx.Client | None = None) -> dict | None:
    token = get_settings().telegram_bot_token.get_secret_value()
    if not token:
        return None
    own = client is None
    client = client or httpx.Client(timeout=15)
    try:
        response = client.post(f"{API}/bot{token}/{method}", json=payload)
        data = response.json()
    except Exception as exc:  # noqa: BLE001 -- a channel failing must not take an alert down
        log.warning("telegram call failed", extra={"method": method, "error": type(exc).__name__})
        return None
    finally:
        if own:
            client.close()
    return data if isinstance(data, dict) and data.get("ok") else None


def start_link(db: Session, user, now: dt.datetime | None = None) -> str:
    """A fresh one-time code for this reader to send the bot."""
    now = now or dt.datetime.now(dt.UTC)
    code = secrets.token_hex(4).upper()
    user.telegram_link_code = code
    user.telegram_link_expires_at = now + CODE_LIFETIME
    db.commit()
    return code


def disconnect(db: Session, user) -> None:
    user.telegram_chat_id = None
    user.telegram_link_code = None
    user.telegram_link_expires_at = None
    db.commit()


def apply_updates(db: Session, updates: list[dict], now: dt.datetime | None = None) -> int:
    """Link every chat that sent a valid, unexpired `/start CODE`. Returns how many."""
    from app.models.user import User

    now = now or dt.datetime.now(dt.UTC)
    linked = 0
    for update in updates:
        message = update.get("message") or {}
        text = (message.get("text") or "").strip()
        chat = (message.get("chat") or {}).get("id")
        if not text.startswith("/start") or chat is None:
            continue
        code = text.split(maxsplit=1)[1].strip().upper() if " " in text else ""
        if not code:
            continue
        user = db.scalar(select(User).where(User.telegram_link_code == code))
        if user is None or not user.telegram_link_expires_at or user.telegram_link_expires_at <= now:
            continue
        user.telegram_chat_id = int(chat)
        user.telegram_link_code = None
        user.telegram_link_expires_at = None
        linked += 1
    if linked:
        db.commit()
    return linked


#: The last update id seen, so each poll asks only for newer ones. In memory:
#: Telegram keeps updates for a day, and applying one twice links nothing new
#: because the code is cleared on first use.
_offset: int | None = None


def poll_links(db: Session, client: httpx.Client | None = None) -> int:
    """Read the bot's new messages and link any chat that sent its code."""
    global _offset
    if not configured():
        return 0
    payload = {"timeout": 0, "allowed_updates": ["message"]}
    if _offset is not None:
        payload["offset"] = _offset
    data = _call("getUpdates", payload, client)
    updates = (data or {}).get("result") or []
    if updates:
        _offset = max(int(update.get("update_id", 0)) for update in updates) + 1
    return apply_updates(db, updates)


def send_to(db: Session, user, subject: str, text: str, client: httpx.Client | None = None) -> bool:
    """Send one alert to this reader's chat, if they connected one."""
    chat = getattr(user, "telegram_chat_id", None)
    if not configured() or not chat:
        return False
    body = f"{subject}\n\n{text}"[:MAX_TEXT]
    return _call("sendMessage", {"chat_id": chat, "text": body, "disable_web_page_preview": True}, client) is not None

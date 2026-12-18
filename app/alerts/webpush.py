"""Urgent alerts as browser notifications (Web Push). Off without keys.

Nothing here runs until both `VAPID_PUBLIC_KEY` and `VAPID_PRIVATE_KEY` are
set and the optional `pywebpush` package is installed (`pip install
.[push]`): the settings card says notifications are not available here and
`send_to` returns False. The keys are a secret pair this installation makes
once; they were deliberately not generated here.

With them, a reader allows notifications in their browser, the service
worker (web/public/sw.js) subscribes with the public key, and the browser's
push endpoint is stored. Urgent alerts then also arrive as a notification
that opens the item. An endpoint the push service says is gone (404 or 410)
is deleted, as the protocol asks.
"""

from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.logging import get_logger

log = get_logger("alerts")

MAX_PER_USER = 10


def _library():
    try:
        from pywebpush import WebPushException, webpush
    except ImportError:
        return None
    return webpush, WebPushException


def configured() -> bool:
    settings = get_settings()
    return bool(
        settings.vapid_public_key.strip()
        and settings.vapid_private_key.get_secret_value()
        and _library() is not None
    )


def public_key() -> str | None:
    if not configured():
        return None
    return get_settings().vapid_public_key.strip()


def subscriptions(db: Session, user) -> list:
    from app.models.workspace import PushSubscription

    return list(db.scalars(select(PushSubscription).where(PushSubscription.user_id == user.id)))


def subscribe(db: Session, user, endpoint: str, p256dh: str, auth: str):
    """Store this browser's endpoint for this person. One row per endpoint."""
    from app.models.workspace import PushSubscription

    if not endpoint.startswith("https://") or not p256dh or not auth:
        raise ValueError("That is not a push subscription.")
    row = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == endpoint))
    if row is None:
        if len(subscriptions(db, user)) >= MAX_PER_USER:
            raise ValueError(f"Notifications are on in {MAX_PER_USER} browsers already.")
        row = PushSubscription(user_id=user.id, endpoint=endpoint)
        db.add(row)
    row.user_id, row.p256dh, row.auth = user.id, p256dh, auth
    db.commit()
    return row


def unsubscribe(db: Session, user, endpoint: str) -> bool:
    from app.models.workspace import PushSubscription

    row = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == endpoint))
    if row is None or row.user_id != user.id:
        return False
    db.delete(row)
    db.commit()
    return True


def send_to(db: Session, user, subject: str, text: str, url: str | None = None) -> bool:
    """A notification on every browser this person allowed. True if any took it."""
    if not configured():
        return False
    webpush, web_push_exception = _library()
    settings = get_settings()
    payload = json.dumps({"title": subject[:120], "body": text[:300], "url": url or "/overview"})
    sent = False
    for row in subscriptions(db, user):
        try:
            webpush(
                subscription_info={"endpoint": row.endpoint, "keys": {"p256dh": row.p256dh, "auth": row.auth}},
                data=payload,
                vapid_private_key=settings.vapid_private_key.get_secret_value(),
                vapid_claims={"sub": settings.vapid_contact or "mailto:support@marketgrind.invalid"},
                ttl=24 * 3600,
            )
            sent = True
        except web_push_exception as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if status in (404, 410):
                db.delete(row)
                db.commit()
            else:
                log.warning("web push failed", extra={"user_id": user.id, "status": status})
        except Exception as exc:  # noqa: BLE001 -- a channel failing must not take an alert down
            log.warning("web push failed", extra={"user_id": user.id, "error": type(exc).__name__})
    return sent

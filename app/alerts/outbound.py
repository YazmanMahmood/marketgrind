"""One short alert to one reader, on every channel they have switched on.

The digest and the immediate article alert have their own renderers and
claim articles so nothing is sent twice. The newer alerts -- a price that
crossed a threshold, a tender closing in two days, a supplier in the news --
are not about one article each, so they come through here: a subject, a few
lines, a link back into the app, recorded as a `notifications` row like
everything else this product sends.

The same rules as every other message: nothing to a suppressed address,
nothing when the reader turned urgent alerts off, and a delivery failure is
recorded, not raised. Telegram, when configured for the reader, gets the
same text (app/alerts/telegram.py).
"""

from __future__ import annotations

import datetime as dt
import html as html_lib

from sqlalchemy.orm import Session

from app.logging import get_logger
from app.models.enums import DeliveryStatus, NotificationChannel, NotificationKind
from app.models.matching import Notification

log = get_logger("alerts")


def wants_alerts(user, kind: NotificationKind = NotificationKind.IMMEDIATE) -> bool:
    """Whether this reader takes this kind of message. A weekly brief follows
    the digest switch; everything else the urgent-alerts one."""
    switch = (
        getattr(user, "digest_enabled", True)
        if kind in (NotificationKind.WEEKLY, NotificationKind.DIGEST)
        else getattr(user, "immediate_alerts_enabled", True)
    )
    return bool(
        getattr(user, "is_active", True)
        and switch
        and getattr(user, "email_suppressed_at", None) is None
    )


def render(subject: str, lines: list[str], link: str | None) -> tuple[str, str]:
    """A plain message in both bodies: the lines, then the link."""
    parts = list(lines)
    if link:
        parts.append(f"Open it: {link}")
    text = "\n\n".join(parts)
    paragraphs = "".join(f"<p>{html_lib.escape(line)}</p>" for line in lines)
    anchor = f'<p><a href="{html_lib.escape(link)}">Open it in MarketGrind</a></p>' if link else ""
    body = (
        '<!doctype html><html><body style="font-family:Arial,sans-serif;font-size:15px;'
        f'line-height:22px"><h1 style="font-size:18px">{html_lib.escape(subject)}</h1>'
        f"{paragraphs}{anchor}</body></html>"
    )
    return body, text


def send_alert(
    db: Session,
    user,
    subject: str,
    lines: list[str],
    link: str | None = None,
    provider=None,
    kind: NotificationKind = NotificationKind.IMMEDIATE,
) -> bool:
    """Send one alert. Returns whether it went out on at least one channel."""
    if not wants_alerts(user, kind):
        return False

    from app.email import EmailMessage
    from app.email.providers import get_provider

    provider = provider or get_provider()
    html_body, text_body = render(subject, lines, link)
    notification = Notification(
        user_id=user.id,
        channel=NotificationChannel.EMAIL,
        kind=kind,
        subject=subject,
        item_count=0,
        status=DeliveryStatus.QUEUED,
    )
    db.add(notification)
    db.flush()
    try:
        result = provider.send(
            EmailMessage(
                to=user.email, subject=subject, html=html_body, text=text_body,
                to_name=user.full_name or None,
            )
        )
    except Exception as exc:  # noqa: BLE001 -- a failed send is recorded, not raised
        notification.status = DeliveryStatus.FAILED
        notification.error = str(exc)[:500]
        db.commit()
        log.warning("alert failed", extra={"user_id": user.id, "error": str(exc)[:200]})
        return False

    notification.status = DeliveryStatus.SENT if result.ok else DeliveryStatus.FAILED
    notification.sent_at = dt.datetime.now(dt.UTC) if result.ok else None
    notification.provider_message_id = result.message_id
    notification.error = result.error
    db.commit()

    sent = bool(result.ok)
    from app.alerts.schedule import in_quiet_hours

    if in_quiet_hours(user):
        # Email waits in the inbox; a phone that buzzes at 2 am does not.
        return sent
    try:
        from app.alerts import telegram
    except ImportError:
        return sent
    sent = telegram.send_to(db, user, subject, text_body) or sent
    from app.alerts import webpush

    return webpush.send_to(db, user, subject, " ".join(lines)[:300], link) or sent

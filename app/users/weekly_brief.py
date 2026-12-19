"""The weekly brief: one page a business can read in two minutes, or share.

Three parts, each already computed elsewhere and only gathered here: the
week's top developments (the overview's ranking, so Today and the brief
agree), the cost exposure for the week as a range (the overview's distinct
changes, never a midpoint), and what to watch next week from official
calendars. Nothing is written by a model for the brief, so nothing in it can
say more than its parts.

Sent by email once a week at the reader's digest hour on their clock, shown
in the app under Market, printable as a PDF by the browser, and shareable
by a signed link that stops working after seven days.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import countries
from app.alerts.tokens import make_token, read_token
from app.models.enums import NotificationKind
from app.models.matching import Notification
from app.models.user import User

PURPOSE_SHARE = "weekly_brief_share"
SHARE_MAX_AGE_SECONDS = 7 * 24 * 60 * 60
#: Monday is when a week's brief goes.
SEND_WEEKDAY = 0


@dataclass
class BriefItem:
    article_id: int
    title: str
    why: str
    urgent: bool
    source: str | None
    published_at: dt.datetime | None


@dataclass
class Brief:
    business: str
    week_ending: dt.date
    currency: str
    items: list[BriefItem] = field(default_factory=list)
    exposure_low: float = 0.0
    exposure_high: float = 0.0
    priced: int = 0
    can_price: bool = False
    total_items: int = 0
    urgent_count: int = 0
    upcoming: list = field(default_factory=list)


def build(db: Session, user: User, today: dt.date | None = None) -> Brief:
    """The brief for the seven days to today, from the overview and calendar."""
    from app import watch_next
    from app.users import overview as overview_module
    from app.users.feed import explain_match

    data = overview_module.build(db, user)
    profile = user.profile
    brief = Brief(
        business=user.company_name or user.full_name or "Your business",
        week_ending=today or dt.date.today(),
        currency=(profile.currency if profile else None) or countries.DEFAULT_CURRENCY,
        exposure_low=float(data.exposure_low),
        exposure_high=float(data.exposure_high),
        priced=data.priced_count,
        can_price=bool(data.can_price),
        total_items=data.total_items,
        urgent_count=data.urgent_count,
    )
    seen: set[int] = set()
    for item in [*data.risks, *data.opportunities, *data.recent]:
        if item.article.id in seen:
            continue
        seen.add(item.article.id)
        brief.items.append(
            BriefItem(
                article_id=item.article.id,
                title=item.article.display_title,
                why=explain_match(item.match),
                urgent=item.urgent,
                source=item.article.source.name if item.article.source else None,
                published_at=item.article.published_at,
            )
        )
        if len(brief.items) == 5:
            break
    markets = profile.market_codes if profile else (countries.DEFAULT_COUNTRY,)
    brief.upcoming = watch_next.upcoming(markets, days=7, today=brief.week_ending)
    return brief


def lines(brief: Brief) -> list[str]:
    """The brief as plain lines, for the email."""
    out = [f"The week to {brief.week_ending:%d %b %Y} for {brief.business}."]
    out.append(
        f"{brief.total_items} developments reached you; {brief.urgent_count} were urgent."
    )
    if brief.exposure_high > 0:
        low = countries.abbreviate_money(brief.exposure_low, brief.currency)
        high = countries.abbreviate_money(brief.exposure_high, brief.currency)
        out.append(
            f"What this week's priced changes may add to your costs: {low} to {high} a month, "
            f"from {brief.priced} distinct changes. An estimate, not financial advice."
        )
    for index, item in enumerate(brief.items, start=1):
        source = f" ({item.source})" if item.source else ""
        out.append(f"{index}. {item.title}{source} — {item.why}")
    if brief.upcoming:
        out.append("Next week, from official calendars:")
        for event in brief.upcoming:
            out.append(f"{event.date:%d %b}: {event.title} ({event.source_name})")
    return out


def _purpose(version: int) -> str:
    # The version is part of what is signed, so a link made under an older
    # version fails verification exactly like a forged one.
    return f"{PURPOSE_SHARE}:v{int(version or 0)}"


def share_token(user: User, now: dt.datetime | None = None) -> str:
    """A seven-day link to this business's brief, under its current share version."""
    user.brief_shared_at = now or dt.datetime.now(dt.UTC)
    return make_token(user.id, _purpose(user.brief_share_version), now=now)


def stop_sharing(user: User) -> None:
    """Withdraw every share link made so far. New links can still be made."""
    user.brief_share_version = int(user.brief_share_version or 0) + 1
    user.brief_shared_at = None


def shared_until(user: User, now: dt.datetime | None = None) -> dt.datetime | None:
    """When the newest live link expires, or None when none can be live."""
    if user.brief_shared_at is None:
        return None
    until = user.brief_shared_at + dt.timedelta(seconds=SHARE_MAX_AGE_SECONDS)
    return until if until > (now or dt.datetime.now(dt.UTC)) else None


def shared_user(db: Session, token: str, now: dt.datetime | None = None) -> User | None:
    """The business a link belongs to, if the link is still good: signed,
    under seven days old, and made under the business's current version."""
    from app.alerts.tokens import read_unverified_payload

    payload = read_unverified_payload(token) or {}
    claimed = str(payload.get("p", ""))
    if not claimed.startswith(f"{PURPOSE_SHARE}:v"):
        return None
    user_id = read_token(token, claimed, max_age=SHARE_MAX_AGE_SECONDS, now=now)
    user = db.get(User, user_id) if user_id else None
    if user is None or not user.is_active or claimed != _purpose(user.brief_share_version):
        return None
    return user


def due(db: Session, now: dt.datetime | None = None) -> list[User]:
    """Readers whose brief goes this hour: Monday, at their digest hour, on
    their clock, with the digest on, and none sent in the last six days."""
    from app.timezones import now_for

    moment = now or dt.datetime.now(dt.UTC)
    candidates = db.scalars(
        select(User).where(
            User.is_active.is_(True),
            User.digest_enabled.is_(True),
            User.email_suppressed_at.is_(None),
        )
    )
    out = []
    for user in candidates:
        local = now_for(user, moment)
        if local.weekday() != SEND_WEEKDAY or local.hour != user.digest_hour:
            continue
        recent = db.scalar(
            select(Notification.id).where(
                Notification.user_id == user.id,
                Notification.kind == NotificationKind.WEEKLY,
                Notification.created_at >= moment - dt.timedelta(days=6),
            )
        )
        if recent is None:
            out.append(user)
    return out


def send_due(db: Session, send=None) -> int:
    from app.alerts.outbound import send_alert
    from app.alerts.render import base_url

    send = send or send_alert
    count = 0
    for user in due(db):
        brief = build(db, user)
        subject = f"Your week: {brief.total_items} developments, {brief.urgent_count} urgent"
        if send(db, user, subject, lines(brief), f"{base_url()}/market/brief", kind=NotificationKind.WEEKLY):
            count += 1
    return count

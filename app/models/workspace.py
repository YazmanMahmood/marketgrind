"""Things a reader sets up for themselves: price watches, and later notes,
tags, mutes and teams. Kept apart from `user.py`, which is the profile.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


class PriceWatch(Base):
    """"Tell me when diesel goes above Rs X."

    Keyed by the commodity as the facts ledger names it, and by the unit the
    reader saw when they set it, so a per-bag figure never trips a per-litre
    watch. Fires once, on the first verified figure printed after the watch
    was set that is on the far side of the threshold; the reader re-arms it.
    """

    __tablename__ = "price_watches"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    commodity: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    unit: Mapped[str | None] = mapped_column(String(40))
    direction: Mapped[str] = mapped_column(String(5), nullable=False)
    threshold: Mapped[float] = mapped_column(Numeric(18, 4), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_now
    )
    triggered_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    triggered_value: Mapped[float | None] = mapped_column(Numeric(18, 4))
    triggered_fact_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("extracted_facts.id", ondelete="SET NULL")
    )

    __table_args__ = (
        CheckConstraint("direction IN ('above', 'below')", name="price_watch_direction"),
    )


class TeamInvite(Base):
    """An invitation to read a business as a member. A link, used once."""

    __tablename__ = "team_invites"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    #: SHA-256 of the token in the link; the token itself is never stored.
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL")
    )


class ProfileAudit(Base):
    """Who changed the business, and what. One row per change."""

    __tablename__ = "profile_audit"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    actor_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    #: Kept so the line still says who after that account is deleted.
    actor_email: Mapped[str] = mapped_column(String(320), nullable=False)
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    detail: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now)


class PushSubscription(Base):
    """One browser a person allowed notifications in (app/alerts/webpush.py)."""

    __tablename__ = "push_subscriptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    #: The push service's URL for this browser. Unique: one browser, one row.
    endpoint: Mapped[str] = mapped_column(String(1000), nullable=False, unique=True)
    p256dh: Mapped[str] = mapped_column(String(200), nullable=False)
    auth: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now)


class Mute(Base):
    """Something a reader asked not to be shown: a topic, a source or a
    company. Also records a rule's feedback being reset (kind "reset").
    Undoing sets `undone_at`; nothing is deleted."""

    __tablename__ = "mutes"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    #: The topic value, the source id, the normalised company name, or the
    #: match reason being reset.
    value: Mapped[str] = mapped_column(String(200), nullable=False)
    #: What the reader sees: "Fuel", "Dawn", "Lucky Cement".
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now)
    undone_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("kind IN ('topic', 'source', 'company', 'reset')", name="mute_kind"),
    )


class Regulation(Base):
    """One official regulation, with the dates its publisher states
    (app/regulations.py). Shared by every reader in its market."""

    __tablename__ = "regulations"

    id: Mapped[int] = mapped_column(primary_key=True)
    country: Mapped[str] = mapped_column(String(2), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(80), nullable=False)
    #: The publisher's own identifier, e.g. "uksi/2026/1362".
    ref: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    #: As the publisher numbers it, e.g. "S.I. 2026/1362".
    number: Mapped[str] = mapped_column(String(60), nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    summary: Mapped[str | None] = mapped_column(String(2000))
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    issued_on: Mapped[dt.date | None] = mapped_column(Date)
    #: The earliest date it comes into force, as stated; null when none is.
    effective_on: Mapped[dt.date | None] = mapped_column(Date, index=True)
    #: The publisher's subject headings.
    sectors: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    fetched_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now)


class TenderMatch(Base):
    """A tender that matched one business, and its reminders."""

    __tablename__ = "tender_matches"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    tender_id: Mapped[int] = mapped_column(ForeignKey("tenders.id", ondelete="CASCADE"), nullable=False)
    matched_term: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now)
    #: "Remind me": reminders 7 and 2 days before closing.
    watching: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reminded_7_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    reminded_2_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (UniqueConstraint("user_id", "tender_id", name="uq_tender_match"),)


class Share(Base):
    """An item or a company one teammate shared with another, with a comment."""

    __tablename__ = "shares"

    id: Mapped[int] = mapped_column(primary_key=True)
    #: The business both people read.
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    from_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    from_email: Mapped[str] = mapped_column(String(320), nullable=False)
    to_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    article_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("articles.id", ondelete="CASCADE"))
    company_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("tracked_companies.id", ondelete="CASCADE"))
    comment: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now)
    read_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))


class CityPrice(Base):
    """One item's price in one city on one collection day, exactly as the
    Pakistan Bureau of Statistics published it (app/city_prices.py)."""

    __tablename__ = "city_prices"

    id: Mapped[int] = mapped_column(primary_key=True)
    collected_on: Mapped[dt.date] = mapped_column(Date, nullable=False, index=True)
    item: Mapped[str] = mapped_column(String(200), nullable=False)
    unit: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    city: Mapped[str] = mapped_column(String(80), nullable=False)
    low: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    average: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    high: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    #: The release page and the spreadsheet the figures were read from.
    release_url: Mapped[str] = mapped_column(String(500), nullable=False)
    file_url: Mapped[str] = mapped_column(String(500), nullable=False)
    fetched_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now)

    __table_args__ = (UniqueConstraint("collected_on", "item", "city", name="uq_city_price"),)


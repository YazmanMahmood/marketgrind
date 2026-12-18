"""Which articles reached which users, and what was sent.

The rule that shapes this file: **never send the same article to the same user
twice.** That is enforced by a unique constraint in the database, not by a
check in Python. A scheduler that fires twice, a retried job, or two worker
processes during a deploy would all defeat an application-level check; the
database constraint holds regardless.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, vocab
from app.models.enums import (
    DeliveryStatus,
    MatchReason,
    NotificationChannel,
    NotificationKind,
)


class Match(Base):
    """An article that is relevant to a particular user, and why.

    Created by the matching rules in Phase 6. The reason is stored because the
    interface shows it -- "matched: you track Lucky Cement" is far more useful
    than an unexplained item in a feed.
    """

    __tablename__ = "matches"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    article_id: Mapped[int] = mapped_column(
        ForeignKey("articles.id", ondelete="CASCADE"), nullable=False
    )
    reason: Mapped[MatchReason] = mapped_column(vocab(MatchReason, "match_reason"), nullable=False)
    # The specific thing that matched: the topic name, the company name, the
    # city. Shown to the user verbatim.
    matched_value: Mapped[str] = mapped_column(String(200), nullable=False)
    matched_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    # Set once this match has been included in a sent notification, so the
    # digest builder knows what is still outstanding.
    notified_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), index=True)

    # Reading state, for the feed.
    read_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    bookmarked_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)
    #: The reader's verdict on this item: "useful" or "not_relevant"
    #: (app/users/relevance.py). Counted per rule, never used to train
    #: anything.
    feedback: Mapped[str | None] = mapped_column(String(20))
    #: The team's own labels on this item (app/users/notes.py).
    tags: Mapped[list | None] = mapped_column(JSONB)
    feedback_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        # One row per user per article, whatever the reason. This is the
        # constraint that makes duplicate alerts impossible.
        UniqueConstraint("user_id", "article_id", name="uq_matches_user_article"),
        # The digest query: what has this user not been told about yet?
        Index("ix_matches_user_pending", "user_id", "notified_at"),
    )


class Notification(TimestampMixin, Base):
    """One message we tried to deliver.

    Channel is a column rather than a separate table per channel, so adding
    WhatsApp later is a new enum value and a new sender class -- no schema
    change and no second delivery history to reconcile.
    """

    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    channel: Mapped[NotificationChannel] = mapped_column(
        vocab(NotificationChannel, "notification_channel"),
        nullable=False,
        default=NotificationChannel.EMAIL,
    )
    kind: Mapped[NotificationKind] = mapped_column(
        vocab(NotificationKind, "notification_kind"), nullable=False
    )
    subject: Mapped[str | None] = mapped_column(Text)
    # How many articles this message covered. One for an immediate alert, many
    # for a digest.
    item_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    status: Mapped[DeliveryStatus] = mapped_column(
        vocab(DeliveryStatus, "notification_status"),
        nullable=False,
        default=DeliveryStatus.QUEUED,
        index=True,
    )
    sent_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    # The provider's own id for the message, so a bounce or complaint reported
    # later can be traced back to this row.
    provider_message_id: Mapped[str | None] = mapped_column(String(200))
    error: Mapped[str | None] = mapped_column(Text)

    # Engagement, filled in by the tracking pixel and link redirects (Phase 11).
    opened_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    clicked_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    items: Mapped[list["NotificationItem"]] = relationship(
        back_populates="notification", cascade="all, delete-orphan"
    )


class NotificationItem(Base):
    """One article inside one notification.

    This is the permanent record of "this user has already been told about this
    article", and it is what the unique constraint below protects.
    """

    __tablename__ = "notification_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    notification_id: Mapped[int] = mapped_column(
        ForeignKey("notifications.id", ondelete="CASCADE"), nullable=False
    )
    article_id: Mapped[int] = mapped_column(
        ForeignKey("articles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Denormalised from the parent notification purely so the "has this user
    # already seen this article?" check is a single-table lookup on a unique
    # index, with no join, on the hottest query in the send path.
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )

    notification: Mapped[Notification] = relationship(back_populates="items")

    __table_args__ = (
        UniqueConstraint("user_id", "article_id", name="uq_notification_items_user_article"),
    )


class SavedSearch(TimestampMixin, Base):
    """A stored filter, optionally with alerts of its own (Phase 11)."""

    __tablename__ = "saved_searches"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    query: Mapped[str | None] = mapped_column(Text)
    # The filter state: topics, cities, companies, date range. JSON because the
    # set of filters will grow and each one is a UI concern, not a query the
    # database needs to index.
    filters: Mapped[dict | None] = mapped_column(JSONB)
    alert_enabled: Mapped[bool] = mapped_column(
        default=False, nullable=False, server_default="false"
    )
    last_run_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (UniqueConstraint("user_id", "name"),)

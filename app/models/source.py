"""Where articles come from, and how each source is behaving.

`sources.yaml` is the editable list of sources; this table is that list after
it has been loaded, plus the health columns the collector keeps up to date.
The YAML stays the source of truth for *configuration* (tier, method, interval)
and the table owns *state* (last fetch, failures, status).
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, vocab
from app.models.enums import Category, Language, SourceMethod, SourceStatus


class Source(TimestampMixin, Base):
    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(primary_key=True)

    # -- configuration, mirrored from sources.yaml -------------------------
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    domain: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    # Tier is text ("1", "1b", "2", "3b") because the brief's tiers are not
    # plain integers. tier_rank gives something sortable.
    tier: Mapped[str] = mapped_column(String(4), nullable=False, index=True)
    tier_rank: Mapped[int] = mapped_column(Integer, nullable=False, default=99)
    category: Mapped[Category] = mapped_column(
        vocab(Category, "source_category"), nullable=False, default=Category.OTHER
    )
    language: Mapped[Language] = mapped_column(
        vocab(Language, "source_language"), nullable=False, default=Language.ENGLISH
    )
    method: Mapped[SourceMethod] = mapped_column(
        vocab(SourceMethod, "source_method"), nullable=False
    )
    #: ISO 3166 code of the market this source reports on. See
    #: `app/countries.py`; the matcher keeps a reader to their own market.
    country: Mapped[str] = mapped_column(
        String(2), nullable=False, default="PK", server_default="PK", index=True
    )
    feed_url: Mapped[str | None] = mapped_column(Text)
    # Where to start when scraping HTML rather than reading a feed.
    page_url: Mapped[str | None] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # An admin's decision, which beats the file. Null means "follow
    # sources.yaml". Kept separate because sync_sources overwrites every
    # configuration field from the file on every run -- without this column,
    # switching a misbehaving publisher off in the portal would last until the
    # worker's next collection pass, fifteen minutes later, and no longer.
    enabled_override: Mapped[bool | None] = mapped_column(Boolean)
    # How credible this source is, 0-100. Feeds urgency scoring and decides
    # which member of a story cluster is shown first.
    credibility: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    fetch_interval_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    polite_delay_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    notes: Mapped[str | None] = mapped_column(Text)

    # -- health, written by the collector ----------------------------------
    status: Mapped[SourceStatus] = mapped_column(
        vocab(SourceStatus, "source_status"), nullable=False,
        default=SourceStatus.UNKNOWN, index=True,
    )
    last_attempt_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[dt.datetime | None] = mapped_column(
        DateTime(timezone=True), index=True
    )
    # When this source last produced something we had not seen before. A source
    # that fetches fine but has been silent for days is the failure mode that
    # looks healthy, so the admin monitor highlights it separately.
    last_new_item_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    last_http_status: Mapped[int | None] = mapped_column(Integer)
    last_response_ms: Mapped[int | None] = mapped_column(Integer)
    last_error: Mapped[str | None] = mapped_column(Text)
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    robots_allowed: Mapped[bool | None] = mapped_column(Boolean)
    robots_checked_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    # What the feed answered last time, sent back as If-None-Match and
    # If-Modified-Since so an unchanged feed costs the publisher a 304 and
    # us nothing. Raw header values, kept as the server wrote them.
    etag: Mapped[str | None] = mapped_column(String(255))
    last_modified: Mapped[str | None] = mapped_column(String(64))

    fetch_logs: Mapped[list["SourceFetchLog"]] = relationship(
        back_populates="source", cascade="all, delete-orphan"
    )

    @property
    def collecting(self) -> bool:
        """Whether this source is actually collected right now.

        The admin's switch wins over the file. Use `collecting` everywhere
        that asks "should we fetch this"; `enabled` on its own answers a
        different and less useful question.
        """
        return self.enabled if self.enabled_override is None else self.enabled_override

    @property
    def enabled_by_admin(self) -> bool:
        """Whether an admin has overridden the file for this source."""
        return self.enabled_override is not None

    def __repr__(self) -> str:
        return f"<Source {self.slug} tier={self.tier} {self.status}>"


class SourceFetchLog(Base):
    """One row per attempt to fetch one source. Never updated, only inserted.

    This is the evidence behind every number on the admin source monitor. It
    grows steadily; Phase 9 adds a retention job rather than letting it run
    forever.
    """

    __tablename__ = "source_fetch_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(
        ForeignKey("sources.id", ondelete="CASCADE"), nullable=False
    )
    run_id: Mapped[str | None] = mapped_column(String(36), index=True)

    started_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    ok: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    http_status: Mapped[int | None] = mapped_column(Integer)
    response_ms: Mapped[int | None] = mapped_column(Integer)
    items_found: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    items_new: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    # A 304: the fetch succeeded and the document had not changed. Counted
    # apart from other successes so the admin page can say how much of the
    # polling the conditional request is saving.
    not_modified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )

    source: Mapped[Source] = relationship(back_populates="fetch_logs")

    __table_args__ = (
        # The admin monitor's commonest question: "how has this one source
        # been doing lately?"
        Index("ix_source_fetch_log_source_started", "source_id", "started_at"),
    )

"""The tables the admin portal reads.

Every number on every admin page comes from a row in this file, written by the
code that actually did the work. Nothing on those pages is computed from a
guess, a mock or a hard-coded sample. If the admin portal cannot answer a
question, the fix is to record the event here -- not to estimate it in the
template.

SourceFetchLog lives in source.py, next to the table it describes. The rest are
here.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import (
    UniqueConstraint,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, vocab
from app.models.enums import (
    IncidentKind,
    Language,
    LlmPurpose,
    PipelineStage,
    Severity,
    TranslationStatus,
)


class LlmCallLog(Base):
    """One row per call to Groq, successful or not.

    This is what makes the admin page able to say "you have made 412 requests
    today, 3 of them were rate-limited, average latency 1.9 seconds" with
    actual evidence. It is also how we learn Groq's real limits rather than
    guessing at them.
    """

    __tablename__ = "llm_call_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int | None] = mapped_column(
        ForeignKey("articles.id", ondelete="SET NULL"), index=True
    )
    purpose: Mapped[LlmPurpose] = mapped_column(
        vocab(LlmPurpose, "llm_purpose"), nullable=False, index=True
    )
    model: Mapped[str] = mapped_column(String(100), nullable=False)

    started_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    ok: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    http_status: Mapped[int | None] = mapped_column(Integer)
    # Counted separately from other failures: a 429 means slow down, not that
    # something is broken, and the two must not be confused on the health page.
    rate_limited: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    # The model returned something that was not valid JSON, or did not match
    # the schema. Tracked because a rising rate means the prompt needs work.
    invalid_json: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)
    total_tokens: Mapped[int | None] = mapped_column(Integer)

    error: Mapped[str | None] = mapped_column(Text)
    # The model's raw reply, kept only when something went wrong, so a bad
    # output can be read and the prompt fixed. Not kept for successful calls:
    # it would be a large amount of storage for no purpose.
    raw_response: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (Index("ix_llm_call_log_started_ok", "started_at", "ok"),)


class TranslationLog(Base):
    """One row per translation attempt, for the admin translation monitor.

    Keeps a short snippet of the original and the result so Urdu quality can be
    judged side by side before Tier 3b is ever enabled for real users.
    """

    __tablename__ = "translation_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int | None] = mapped_column(
        ForeignKey("articles.id", ondelete="CASCADE"), index=True
    )
    from_language: Mapped[Language] = mapped_column(
        vocab(Language, "translation_from_language"), nullable=False
    )
    to_language: Mapped[Language] = mapped_column(
        vocab(Language, "translation_to_language"), nullable=False, default=Language.ENGLISH
    )
    status: Mapped[TranslationStatus] = mapped_column(
        vocab(TranslationStatus, "translation_log_status"), nullable=False, index=True
    )
    started_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    # Short extracts only -- enough to judge quality, not a stored copy of the
    # article. The full text stays in article_content.
    original_snippet: Mapped[str | None] = mapped_column(Text)
    translated_snippet: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)


class PipelineEvent(Base):
    """A count recorded at one stage of one pipeline run.

    The admin pipeline monitor reads these to show where items are piling up:
    collected 340, deduped to 210, pre-filtered out 90, analysed 118, failed 2.
    Grouped by run_id so a single run can be examined on its own.
    """

    __tablename__ = "pipeline_event"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    stage: Mapped[PipelineStage] = mapped_column(
        vocab(PipelineStage, "pipeline_stage"), nullable=False, index=True
    )
    count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    occurred_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    detail: Mapped[dict | None] = mapped_column(JSONB)

    __table_args__ = (Index("ix_pipeline_event_stage_time", "stage", "occurred_at"),)


class JobRun(Base):
    """One execution of one scheduled job, plus the worker heartbeat.

    Answers the two questions the admin health page asks about the worker: is
    it alive, and when does each job run next.
    """

    __tablename__ = "job_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    started_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    finished_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    ok: Mapped[bool | None] = mapped_column(Boolean)
    next_run_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    items_processed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error: Mapped[str | None] = mapped_column(Text)


class SearchCredit(TimestampMixin, Base):
    """Web-search credits spent, per provider, per month, per reader.

    The provider's free plan is a thousand credits a month and resets on
    the first; this is what keeps competitor discovery under it. One row per
    (provider, month, reader), incremented on each search; the
    installation's figure is the sum. See app/sources/websearch.py.
    """

    __tablename__ = "search_credits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    #: "YYYY-MM", the calendar month the provider counts.
    period: Mapped[str] = mapped_column(String(7), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    used: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    __table_args__ = (UniqueConstraint("provider", "period", "user_id"),)


class Incident(TimestampMixin, Base):
    """Something is broken, or was.

    An incident stays open until the condition clears, which is what makes
    de-bouncing possible: the admin alert email is sent once when the incident
    opens, not every time a detector runs and finds the same problem again.
    """

    __tablename__ = "incidents"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[IncidentKind] = mapped_column(
        vocab(IncidentKind, "incident_kind"), nullable=False, index=True
    )
    severity: Mapped[Severity] = mapped_column(
        vocab(Severity, "incident_severity"), nullable=False, default=Severity.WARNING
    )
    # What broke: a source slug, "groq", "worker", "email".
    component: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    detail: Mapped[dict | None] = mapped_column(JSONB)

    opened_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    resolved_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    # When the admin was emailed. Null means not yet; set means do not email
    # again for this incident.
    notified_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    occurrence_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    __table_args__ = (
        # "Is there already an open incident for this thing?" -- the query the
        # de-bouncing depends on.
        Index("ix_incidents_open", "kind", "component", "resolved_at"),
    )


class LogEntry(Base):
    """Structured application logs, kept for the admin log viewer.

    Only WARNING and above by default. Everything goes to stdout as well; this
    table exists so the log viewer can filter and search without shelling into
    a container, and it is pruned by a retention job rather than kept forever.
    """

    __tablename__ = "log_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    occurred_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    level: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    component: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    # The structured fields that were attached to the log call.
    context: Mapped[dict | None] = mapped_column(JSONB)
    source_slug: Mapped[str | None] = mapped_column(String(80), index=True)

    __table_args__ = (Index("ix_log_entries_time_level", "occurred_at", "level"),)


class AuditLog(Base):
    """Who changed what in the admin portal.

    Overriding a model's judgement, retuning a coefficient or disabling a
    source are all consequential, and six months later the only way to explain
    a number may be to see who changed it and when.
    """

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    occurred_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    # "source.disable", "article.override", "coefficient.update".
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    entity_type: Mapped[str | None] = mapped_column(String(60))
    entity_id: Mapped[str | None] = mapped_column(String(60))
    before: Mapped[dict | None] = mapped_column(JSONB)
    after: Mapped[dict | None] = mapped_column(JSONB)
    ip_address: Mapped[str | None] = mapped_column(String(45))


class TopicSeed(TimestampMixin, Base):
    """Display settings for each topic: label, colour, and whether the impact
    estimator can put numbers against it.

    The topic list itself is fixed in code (app/models/enums.py). This table
    holds the parts that are presentation and policy rather than vocabulary, so
    a colour or a description can be changed without a deployment.
    """

    __tablename__ = "topics"

    slug: Mapped[str] = mapped_column(String(40), primary_key=True)
    label: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    # The one colour used for this topic everywhere: badges, charts, filters.
    # Stored as a hex value so charts and CSS read the same source.
    colour: Mapped[str] = mapped_column(String(7), nullable=False, default="#64748b")
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=99)
    # False means the Phase 8 estimator gives a qualitative answer only.
    impact_quantifiable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class LlmCache(TimestampMixin, Base):
    """An answer we already paid for, keyed by the exact question.

    The expensive calls in this product are the judgements: building a
    business profile from what somebody wrote about their company, deciding
    whether a company named in an article is really their competitor. Neither
    changes between one page load and the next, and asking again costs money,
    latency and a little consistency -- the same question answered twice is
    answered slightly differently, which reads as the product changing its
    mind.

    **Scoped to one user, always.** The `user_id` is part of the lookup, not
    a column that happens to be stored. A cache shared across tenants would
    be the one place in the application where one business's analysis could
    reach another's screen, and the saving is not worth that.

    `prompt_key` is a hash rather than the prompt. A prompt carries a
    business's own description of itself and there is no reason to hold a
    second copy of it here.
    """

    __tablename__ = "llm_cache"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    #: Which question this answers: "business_profile", "competitor_classification".
    task: Mapped[str] = mapped_column(String(60), nullable=False)
    #: SHA-256 of the task and the exact prompt that produced this answer.
    prompt_key: Mapped[str] = mapped_column(String(64), nullable=False)
    #: The parsed JSON the model returned, as text. Stored rather than
    #: re-derived because that is the whole point.
    payload: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    #: Which model answered, so a cached answer can be told apart from one a
    #: different provider would give now.
    model: Mapped[str | None] = mapped_column(String(100))
    #: After this, ask again. A view of a market should not go a season stale.
    expires_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )

    __table_args__ = (
        Index("uq_llm_cache_question", "user_id", "task", "prompt_key", unique=True),
    )

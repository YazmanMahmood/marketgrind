"""The queries behind the admin pages.

Separated from the routes so that each one can be read, reasoned about and
tested on its own, and so that a page is never tempted to work something out
in a template.

Every function here returns real counts from real rows. If a table is empty
the answer is zero, shown as zero -- an admin page that quietly invents a
plausible number is worse than one that admits there is no data yet.
"""

from __future__ import annotations

from app.sources.normalize import escape_like

import datetime as dt
from dataclasses import dataclass, field

from sqlalchemy import Select, desc, func, select
from sqlalchemy.orm import Session

from app.models.content import Article, ArticleContent, ExtractedFact
from app.models.enums import (
    AnalysisStatus,
    LlmPurpose,
    PipelineStage,
    SourceStatus,
    TranslationStatus,
)
from app.models.monitoring import (
    Incident,
    JobRun,
    LlmCallLog,
    PipelineEvent,
    TranslationLog,
)
from app.models.source import Source, SourceFetchLog

#: How stale the worker's last heartbeat may be before the health page calls
#: it late. The worker writes one every 60 seconds, so three minutes is two
#: missed beats -- enough to ride out a slow collection pass without crying
#: wolf, little enough to notice a dead scheduler quickly.
HEARTBEAT_LATE_SECONDS = 180

#: A source that has fetched successfully but produced nothing new for this
#: long is "silent": reachable, apparently healthy, and quietly useless.
SILENT_SOURCE_DAYS = 3


def _collecting():
    """The same "is this collected" expression the collector uses.

    Imported lazily so that app.admin does not pull the whole collection stack
    into the web process just to render a count.
    """
    from app.sources.collector import COLLECTING

    return COLLECTING


def _since(hours: int) -> dt.datetime:
    return dt.datetime.now(dt.UTC) - dt.timedelta(hours=hours)


def _count(db: Session, statement: Select) -> int:
    return db.scalar(statement) or 0


# -- system health -----------------------------------------------------------


@dataclass
class JobHealth:
    job_id: str
    last_started_at: dt.datetime | None = None
    last_finished_at: dt.datetime | None = None
    ok: bool | None = None
    error: str | None = None
    items_processed: int | None = None
    runs_24h: int = 0
    failures_24h: int = 0

    @property
    def state(self) -> str:
        if self.last_started_at is None:
            return "never run"
        if self.ok is False:
            return "failing"
        if self.failures_24h:
            return "unstable"
        return "ok"


def job_health(db: Session) -> list[JobHealth]:
    """The state of each scheduled job, from job_runs.

    This is how the health page knows the worker is alive and doing its work,
    as opposed to alive and stuck -- a process can hold a heartbeat open long
    after its scheduler has stopped firing anything useful.
    """
    since = _since(24)
    results: list[JobHealth] = []

    job_ids = list(db.scalars(select(JobRun.job_id).distinct().order_by(JobRun.job_id)))
    for job_id in job_ids:
        latest = db.scalars(
            select(JobRun)
            .where(JobRun.job_id == job_id)
            .order_by(desc(JobRun.started_at))
            .limit(1)
        ).first()
        if latest is None:
            continue

        results.append(
            JobHealth(
                job_id=job_id,
                last_started_at=latest.started_at,
                last_finished_at=latest.finished_at,
                ok=latest.ok,
                error=latest.error,
                items_processed=latest.items_processed,
                runs_24h=_count(
                    db,
                    select(func.count(JobRun.id)).where(
                        JobRun.job_id == job_id, JobRun.started_at >= since
                    ),
                ),
                failures_24h=_count(
                    db,
                    select(func.count(JobRun.id)).where(
                        JobRun.job_id == job_id,
                        JobRun.started_at >= since,
                        JobRun.ok.is_(False),
                    ),
                ),
            )
        )
    return results


@dataclass
class WorkerHealth:
    last_heartbeat_at: dt.datetime | None = None
    seconds_since: float | None = None

    @property
    def alive(self) -> bool:
        return self.seconds_since is not None and self.seconds_since <= HEARTBEAT_LATE_SECONDS

    @property
    def state(self) -> str:
        if self.last_heartbeat_at is None:
            return "no heartbeat recorded"
        return "ok" if self.alive else "late"


def worker_health(db: Session) -> WorkerHealth:
    """When the worker last proved it was alive.

    Read from job_runs rather than from the heartbeat file, because the web
    container cannot see the worker container's filesystem. The file is for
    Docker's healthcheck; this is for us.
    """
    last = db.scalar(
        select(func.max(JobRun.started_at)).where(JobRun.job_id.in_(("heartbeat", "collect")))
    )
    if last is None:
        return WorkerHealth()

    if last.tzinfo is None:
        last = last.replace(tzinfo=dt.UTC)
    return WorkerHealth(
        last_heartbeat_at=last,
        seconds_since=(dt.datetime.now(dt.UTC) - last).total_seconds(),
    )


# -- sources -----------------------------------------------------------------


@dataclass
class SourceCounts:
    total: int = 0
    enabled: int = 0
    by_status: dict[str, int] = field(default_factory=dict)
    silent: int = 0
    #: Fetches in the last day, and how many of them the server answered
    #: 304 to. The share is what conditional requests are saving.
    fetches_24h: int = 0
    unchanged_24h: int = 0

    @property
    def unchanged_share(self) -> int:
        """Whole-number percentage; 0 when nothing was fetched."""
        return round(100 * self.unchanged_24h / self.fetches_24h) if self.fetches_24h else 0


def source_counts(db: Session) -> SourceCounts:
    counts = SourceCounts(
        total=_count(db, select(func.count(Source.id))),
        enabled=_count(db, select(func.count(Source.id)).where(_collecting())),
    )
    since = dt.datetime.now(dt.UTC) - dt.timedelta(hours=24)
    counts.fetches_24h = _count(
        db, select(func.count(SourceFetchLog.id)).where(SourceFetchLog.started_at >= since)
    )
    counts.unchanged_24h = _count(
        db,
        select(func.count(SourceFetchLog.id)).where(
            SourceFetchLog.started_at >= since, SourceFetchLog.not_modified.is_(True)
        ),
    )
    rows = db.execute(
        select(Source.status, func.count(Source.id)).group_by(Source.status)
    ).all()
    counts.by_status = {str(status.value if status else "unknown"): n for status, n in rows}
    counts.silent = len(silent_sources(db))
    return counts


def silent_sources(db: Session, days: int = SILENT_SOURCE_DAYS) -> list[Source]:
    """Enabled sources that fetch cleanly but have produced nothing new.

    The failure mode that no error log catches: a feed that answers 200 with
    the same ten articles forever. It looks perfectly healthy on every other
    measure.
    """
    cutoff = dt.datetime.now(dt.UTC) - dt.timedelta(days=days)
    return list(
        db.scalars(
            select(Source)
            .where(
                _collecting(),
                Source.status.notin_((SourceStatus.BLOCKED, SourceStatus.UNSUPPORTED)),
                (Source.last_new_item_at.is_(None)) | (Source.last_new_item_at < cutoff),
            )
            .order_by(Source.tier_rank, Source.name)
        )
    )


def sources_with_health(db: Session) -> list[Source]:
    """Every source, worst first, so the problems are at the top of the page."""
    return list(
        db.scalars(
            select(Source).order_by(
                desc(Source.consecutive_failures),
                Source.tier_rank,
                Source.name,
            )
        )
    )


def recent_fetches(db: Session, source_id: int, limit: int = 20) -> list[SourceFetchLog]:
    return list(
        db.scalars(
            select(SourceFetchLog)
            .where(SourceFetchLog.source_id == source_id)
            .order_by(desc(SourceFetchLog.started_at))
            .limit(limit)
        )
    )


# -- the pipeline ------------------------------------------------------------


@dataclass
class PipelineSummary:
    """Counts per stage over a window, and the queue as it stands now."""

    hours: int
    stages: dict[str, int] = field(default_factory=dict)
    pending: int = 0
    skipped: int = 0
    failed: int = 0
    done: int = 0
    articles_total: int = 0
    with_body: int = 0

    @property
    def ordered_stages(self) -> list[tuple[str, int]]:
        """In pipeline order, not alphabetical, so the page reads as a funnel."""
        order = [stage.value for stage in PipelineStage]
        return [(name, self.stages.get(name, 0)) for name in order]


def pipeline_summary(db: Session, hours: int = 24) -> PipelineSummary:
    since = _since(hours)
    summary = PipelineSummary(hours=hours)

    rows = db.execute(
        select(PipelineEvent.stage, func.sum(PipelineEvent.count))
        .where(PipelineEvent.occurred_at >= since)
        .group_by(PipelineEvent.stage)
    ).all()
    summary.stages = {str(stage.value): int(total or 0) for stage, total in rows}

    status_rows = db.execute(
        select(Article.analysis_status, func.count(Article.id)).group_by(Article.analysis_status)
    ).all()
    by_status = {status: n for status, n in status_rows}
    summary.pending = by_status.get(AnalysisStatus.PENDING, 0)
    summary.skipped = by_status.get(AnalysisStatus.SKIPPED, 0)
    summary.failed = by_status.get(AnalysisStatus.FAILED, 0)
    summary.done = by_status.get(AnalysisStatus.DONE, 0)
    summary.articles_total = sum(by_status.values())
    summary.with_body = _count(db, select(func.count(ArticleContent.article_id)))
    return summary


def recent_runs(db: Session, limit: int = 12) -> list[dict]:
    """The most recent pipeline runs, one row each, newest first."""
    run_ids = list(
        db.scalars(
            select(PipelineEvent.run_id)
            .group_by(PipelineEvent.run_id)
            .order_by(desc(func.max(PipelineEvent.occurred_at)))
            .limit(limit)
        )
    )
    if not run_ids:
        return []

    rows = db.execute(
        select(
            PipelineEvent.run_id,
            PipelineEvent.stage,
            func.sum(PipelineEvent.count),
            func.max(PipelineEvent.occurred_at),
        )
        .where(PipelineEvent.run_id.in_(run_ids))
        .group_by(PipelineEvent.run_id, PipelineEvent.stage)
    ).all()

    runs: dict[str, dict] = {run_id: {"run_id": run_id, "stages": {}} for run_id in run_ids}
    for run_id, stage, total, occurred in rows:
        runs[run_id]["stages"][str(stage.value)] = int(total or 0)
        current = runs[run_id].get("occurred_at")
        if current is None or occurred > current:
            runs[run_id]["occurred_at"] = occurred

    return [runs[run_id] for run_id in run_ids]


# -- Groq --------------------------------------------------------------------


@dataclass
class LlmSummary:
    hours: int
    calls: int = 0
    ok: int = 0
    failed: int = 0
    rate_limited: int = 0
    invalid_json: int = 0
    retries: int = 0
    avg_latency_ms: float | None = None
    p95_latency_ms: int | None = None
    total_tokens: int = 0
    by_purpose: dict[str, int] = field(default_factory=dict)
    by_model: dict[str, int] = field(default_factory=dict)

    @property
    def success_rate(self) -> float | None:
        return (self.ok / self.calls) if self.calls else None


def llm_summary(db: Session, hours: int = 24) -> LlmSummary:
    """Real usage, from one row per call.

    This is also how we learn what Groq's limits actually are in practice,
    rather than writing a guessed number into the documentation.
    """
    since = _since(hours)
    base = LlmCallLog.started_at >= since
    summary = LlmSummary(hours=hours)

    summary.calls = _count(db, select(func.count(LlmCallLog.id)).where(base))
    if not summary.calls:
        return summary

    summary.ok = _count(db, select(func.count(LlmCallLog.id)).where(base, LlmCallLog.ok.is_(True)))
    summary.failed = summary.calls - summary.ok
    summary.rate_limited = _count(
        db, select(func.count(LlmCallLog.id)).where(base, LlmCallLog.rate_limited.is_(True))
    )
    summary.invalid_json = _count(
        db, select(func.count(LlmCallLog.id)).where(base, LlmCallLog.invalid_json.is_(True))
    )
    summary.retries = int(
        db.scalar(select(func.sum(LlmCallLog.retry_count)).where(base)) or 0
    )
    summary.total_tokens = int(
        db.scalar(select(func.sum(LlmCallLog.total_tokens)).where(base)) or 0
    )

    average = db.scalar(
        select(func.avg(LlmCallLog.latency_ms)).where(base, LlmCallLog.ok.is_(True))
    )
    summary.avg_latency_ms = float(average) if average is not None else None

    # The slow tail is what a person actually feels, and an average hides it.
    latencies = sorted(
        value
        for value in db.scalars(
            select(LlmCallLog.latency_ms).where(base, LlmCallLog.latency_ms.is_not(None))
        )
    )
    if latencies:
        summary.p95_latency_ms = latencies[min(int(len(latencies) * 0.95), len(latencies) - 1)]

    summary.by_purpose = {
        str(purpose.value): n
        for purpose, n in db.execute(
            select(LlmCallLog.purpose, func.count(LlmCallLog.id))
            .where(base)
            .group_by(LlmCallLog.purpose)
        ).all()
    }
    summary.by_model = {
        str(model): n
        for model, n in db.execute(
            select(LlmCallLog.model, func.count(LlmCallLog.id))
            .where(base)
            .group_by(LlmCallLog.model)
        ).all()
    }
    return summary


def llm_failures(db: Session, limit: int = 25) -> list[LlmCallLog]:
    """Recent failed calls, with the raw reply kept for the bad-JSON ones.

    Reading what the model actually said is the only way to fix a prompt, so
    the failures page shows it.
    """
    return list(
        db.scalars(
            select(LlmCallLog)
            .where(LlmCallLog.ok.is_(False))
            .order_by(desc(LlmCallLog.started_at))
            .limit(limit)
        )
    )


def llm_calls_by_hour(db: Session, hours: int = 24) -> list[tuple[dt.datetime, int]]:
    """Calls per hour, for the chart. Real rows, bucketed by the database."""
    since = _since(hours)
    bucket = func.date_trunc("hour", LlmCallLog.started_at).label("bucket")
    rows = db.execute(
        select(bucket, func.count(LlmCallLog.id))
        .where(LlmCallLog.started_at >= since)
        .group_by(bucket)
        .order_by(bucket)
    ).all()
    return [(when, int(count)) for when, count in rows]


# -- translation -------------------------------------------------------------


@dataclass
class TranslationSummary:
    hours: int
    attempts: int = 0
    done: int = 0
    failed: int = 0
    avg_latency_ms: float | None = None
    articles_pending: int = 0


def translation_summary(db: Session, hours: int = 168) -> TranslationSummary:
    """A week by default: Urdu sources are off, so there will be few rows and
    a 24-hour window would usually show nothing at all."""
    since = _since(hours)
    base = TranslationLog.started_at >= since
    summary = TranslationSummary(hours=hours)

    summary.attempts = _count(db, select(func.count(TranslationLog.id)).where(base))
    summary.done = _count(
        db,
        select(func.count(TranslationLog.id)).where(
            base, TranslationLog.status == TranslationStatus.DONE
        ),
    )
    summary.failed = _count(
        db,
        select(func.count(TranslationLog.id)).where(
            base, TranslationLog.status == TranslationStatus.FAILED
        ),
    )
    average = db.scalar(select(func.avg(TranslationLog.latency_ms)).where(base))
    summary.avg_latency_ms = float(average) if average is not None else None
    summary.articles_pending = _count(
        db,
        select(func.count(Article.id)).where(
            Article.translation_status == TranslationStatus.PENDING
        ),
    )
    return summary


def recent_translations(db: Session, limit: int = 30) -> list[TranslationLog]:
    """The side-by-side review list: original snippet beside the English."""
    return list(
        db.scalars(
            select(TranslationLog).order_by(desc(TranslationLog.started_at)).limit(limit)
        )
    )


# -- articles and analysis quality -------------------------------------------


@dataclass
class AnalysisQuality:
    """How good the analysis looks, measured by how often a person corrects it.

    The override rate is the cheapest honest proxy we have for accuracy. It is
    not perfect -- an admin only corrects what they happen to read -- and the
    page says so rather than presenting it as a precision score.
    """

    analysed: int = 0
    overridden: int = 0
    relevant: int = 0
    irrelevant: int = 0
    prefiltered_out: int = 0
    with_facts: int = 0
    facts_total: int = 0

    @property
    def override_rate(self) -> float | None:
        return (self.overridden / self.analysed) if self.analysed else None


def analysis_quality(db: Session, days: int = 7) -> AnalysisQuality:
    since = dt.datetime.now(dt.UTC) - dt.timedelta(days=days)
    recent = Article.fetched_at >= since

    quality = AnalysisQuality(
        analysed=_count(
            db,
            select(func.count(Article.id)).where(
                recent, Article.analysis_status == AnalysisStatus.DONE
            ),
        ),
        overridden=_count(
            db,
            select(func.count(Article.id)).where(recent, Article.overridden_by_admin.is_(True)),
        ),
        relevant=_count(
            db, select(func.count(Article.id)).where(recent, Article.relevant.is_(True))
        ),
        irrelevant=_count(
            db, select(func.count(Article.id)).where(recent, Article.relevant.is_(False))
        ),
        prefiltered_out=_count(
            db,
            select(func.count(Article.id)).where(
                recent, Article.analysis_status == AnalysisStatus.SKIPPED
            ),
        ),
        facts_total=_count(
            db,
            select(func.count(ExtractedFact.id))
            .join(Article, ExtractedFact.article_id == Article.id)
            .where(recent),
        ),
    )
    quality.with_facts = _count(
        db,
        select(func.count(func.distinct(ExtractedFact.article_id)))
        .join(Article, ExtractedFact.article_id == Article.id)
        .where(recent),
    )
    return quality


def topic_breakdown(db: Session, days: int = 7) -> list[tuple[str, int]]:
    """What the analysed articles were about. Real counts, for the chart."""
    since = dt.datetime.now(dt.UTC) - dt.timedelta(days=days)
    rows = db.execute(
        select(Article.topic, func.count(Article.id))
        .where(
            Article.fetched_at >= since,
            Article.analysis_status == AnalysisStatus.DONE,
            Article.topic.is_not(None),
        )
        .group_by(Article.topic)
        .order_by(desc(func.count(Article.id)))
    ).all()
    return [(str(topic.value), int(count)) for topic, count in rows]


def browse_articles(
    db: Session,
    status: str | None = None,
    topic: str | None = None,
    relevant: bool | None = None,
    source_id: int | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Article], int]:
    """The article list, with the filters the review page offers.

    Returns the page and the total, so the template can say "showing 50 of
    312" rather than leaving the reader to guess.
    """
    conditions = []
    if status:
        try:
            conditions.append(Article.analysis_status == AnalysisStatus(status))
        except ValueError:
            pass
    if topic:
        conditions.append(Article.topic == topic)
    if relevant is not None:
        conditions.append(Article.relevant.is_(relevant))
    if source_id:
        conditions.append(Article.source_id == source_id)
    if search:
        conditions.append(Article.title.ilike(f"%{escape_like(search.strip())}%", escape="\\"))

    total = _count(db, select(func.count(Article.id)).where(*conditions))
    articles = list(
        db.scalars(
            select(Article)
            .where(*conditions)
            .order_by(desc(Article.fetched_at))
            .limit(limit)
            .offset(offset)
        )
    )
    return articles, total


# -- incidents ---------------------------------------------------------------


def open_incidents(db: Session) -> list[Incident]:
    """Unresolved incidents, newest first. Phase 9 fills this table; the
    health page reads it from the start so that it is never a surprise."""
    return list(
        db.scalars(
            select(Incident)
            .where(Incident.resolved_at.is_(None))
            .order_by(desc(Incident.opened_at))
        )
    )


# -- the impact estimator ----------------------------------------------------


@dataclass
class CoefficientRow:
    """One tunable dial, with whether it still matches what the code ships."""

    row: object
    default_low: float | None
    default_high: float | None

    @property
    def edited(self) -> bool:
        if self.default_low is None:
            return False
        return (
            float(self.row.value_low) != self.default_low
            or float(self.row.value_high) != self.default_high
        )

    @property
    def unknown(self) -> bool:
        """True for a row the code has no default for -- usually a dial that
        was removed in a later version and left behind in the database."""
        return self.default_low is None


def impact_coefficients(db: Session) -> list[CoefficientRow]:
    """Every coefficient, in a sensible reading order, against its default.

    The default is carried alongside so the page can mark what an admin has
    changed. Without that, a retuned system looks exactly like a fresh one and
    nobody can tell which numbers have been touched.
    """
    from app.impact.coefficients import DEFAULTS
    from app.models.impact import ImpactCoefficient

    shipped = {
        (item.topic.value, item.key, item.industry): item for item in DEFAULTS
    }
    rows = db.scalars(
        select(ImpactCoefficient).order_by(
            ImpactCoefficient.topic, ImpactCoefficient.key, ImpactCoefficient.industry
        )
    ).all()

    out = []
    for row in rows:
        default = shipped.get((row.topic.value, row.key, row.industry))
        out.append(
            CoefficientRow(
                row=row,
                default_low=default.low if default else None,
                default_high=default.high if default else None,
            )
        )
    return out


def missing_coefficients(db: Session) -> list:
    """Dials the code uses that have no row to edit.

    They still work -- the loader falls back to the shipped default -- but an
    admin cannot retune what is not there, so the page says which migration is
    outstanding rather than leaving a silent gap.
    """
    from app.impact.coefficients import DEFAULTS
    from app.models.impact import ImpactCoefficient

    present = {
        (row.topic.value, row.key, row.industry)
        for row in db.scalars(select(ImpactCoefficient))
    }
    return [
        item
        for item in DEFAULTS
        if (item.topic.value, item.key, item.industry) not in present
    ]


@dataclass
class EstimateSummary:
    """How the estimator is doing, counted from rows it actually wrote."""

    total: int = 0
    estimated: int = 0
    unestimable: int = 0
    by_reason: list[tuple[str, int]] = field(default_factory=list)
    by_topic: list[tuple[str, int]] = field(default_factory=list)
    by_confidence: list[tuple[str, int]] = field(default_factory=list)

    @property
    def estimable_share(self) -> float:
        return (self.estimated / self.total) if self.total else 0.0


def estimate_summary(db: Session, days: int = 7) -> EstimateSummary:
    """What the estimator managed to answer, and what stopped it.

    `by_reason` is the one worth watching. A reason that dominates the list is
    either a formula that is too strict or a profile question people are not
    answering -- and both are fixable, but only if the counts are visible.
    """
    from app.models.impact import ImpactEstimate

    since = dt.datetime.now(dt.UTC) - dt.timedelta(days=days)
    base = select(ImpactEstimate).where(ImpactEstimate.created_at >= since).subquery()

    summary = EstimateSummary()
    summary.total = _count(db, select(func.count()).select_from(base))
    summary.estimated = _count(
        db, select(func.count()).select_from(base).where(base.c.estimated.is_(True))
    )
    summary.unestimable = summary.total - summary.estimated

    summary.by_reason = [
        (reason or "unspecified", count)
        for reason, count in db.execute(
            select(base.c.unestimable_reason, func.count())
            .where(base.c.estimated.is_(False))
            .group_by(base.c.unestimable_reason)
            .order_by(desc(func.count()))
            .limit(10)
        ).all()
    ]
    summary.by_topic = [
        (topic, count)
        for topic, count in db.execute(
            select(base.c.topic, func.count())
            .group_by(base.c.topic)
            .order_by(desc(func.count()))
        ).all()
    ]
    summary.by_confidence = [
        (confidence or "none", count)
        for confidence, count in db.execute(
            select(base.c.confidence, func.count())
            .where(base.c.estimated.is_(True))
            .group_by(base.c.confidence)
            .order_by(desc(func.count()))
        ).all()
    ]
    return summary


# -- article bodies ----------------------------------------------------------


@dataclass
class BodyCoverage:
    """How many recent articles we actually have the text of.

    The most important number on the pipeline page, and the one that was
    missing while the product was quietly analysing headlines. An article
    without a body can be summarised and categorised perfectly well -- which
    is why the failure looked like success for three phases -- but it can
    never yield a figure, so this is the ceiling on how much of the Business
    Impact Estimator can ever fire.
    """

    counts: dict[str, int] = field(default_factory=dict)
    #: (name, attempted, succeeded). Attempted, not collected -- see
    #: `body_coverage` for why that distinction cost me a wrong conclusion.
    worst_sources: list[tuple[str, int, int]] = field(default_factory=list)

    @property
    def total(self) -> int:
        return sum(self.counts.values())

    @property
    def done(self) -> int:
        return self.counts.get("done", 0)

    @property
    def share(self) -> float:
        return (self.done / self.total) if self.total else 0.0

    @property
    def waiting(self) -> int:
        return self.counts.get("pending", 0)


def body_coverage(db: Session, days: int = 7) -> BodyCoverage:
    """Body extraction, counted, with the sources doing worst at it.

    `worst_sources` is (name, attempted, succeeded), and *attempted* is the
    word that matters. The first version of this counted every collected
    article as a denominator, so a publisher whose feed is mostly sport
    appeared as a publisher we could not read: The News International showed
    7/30 and I concluded its pages were paywalled. Twenty-three of those
    thirty were never fetched at all -- our own headline filter had skipped
    them, correctly, as cricket and showbiz.

    A number that mixes "we chose not to ask" with "we asked and failed"
    cannot answer the question an operator has, which is whether a source is
    broken. Skipped and pending articles are excluded from both halves here,
    so a low score now means what it looks like it means.
    """
    from app.models.content import Article

    since = dt.datetime.now(dt.UTC) - dt.timedelta(days=days)
    coverage = BodyCoverage()

    rows = db.execute(
        select(Article.body_status, func.count(Article.id))
        .where(Article.fetched_at >= since)
        .group_by(Article.body_status)
    ).all()
    coverage.counts = {
        str(getattr(status, "value", status)): count for status, count in rows
    }

    # Only statuses that mean we actually went and asked. SKIPPED and PENDING
    # are our own decisions, not the publisher's.
    attempted = ("DONE", "EMPTY", "FAILED", "DISALLOWED")
    per_source = db.execute(
        select(
            Source.name,
            func.count(Article.id),
            func.count(Article.id).filter(Article.body_status == "DONE"),
        )
        .join(Article, Article.source_id == Source.id)
        .where(Article.fetched_at >= since, Article.body_status.in_(attempted))
        .group_by(Source.name)
        .order_by(func.count(Article.id).desc())
    ).all()
    coverage.worst_sources = sorted(
        ((name, tried, done) for name, tried, done in per_source if tried),
        key=lambda row: (row[2] / row[1], -row[1]),
    )[:8]
    return coverage

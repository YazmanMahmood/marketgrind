"""What is broken, written down once, and cleared when it stops.

The incidents table and the admin page that lists it have existed since
Phase 1; until now nothing wrote a row. Three detectors do:

  SOURCE_DOWN     a collecting source that has been failing for a day: its
                  last success is over 24 hours old (or it has never
                  succeeded and has failed three times running) and the
                  collector tried it in the last day. One incident per
                  source, by slug.
  GROQ_FAILING    the day's model allowance is spent: a call in the last
                  hour was refused for the daily limit ("per day", TPD,
                  RPD), as the call log records it. Component
                  `llm-daily-budget`. The minute limit is not an incident;
                  it clears before anyone could read about it.
  WORKER_SILENT   no job has started in a quarter of an hour, or none ever
                  has. Read from job_runs, which the web container can see
                  and the heartbeat file is not.

An incident stays open while the condition holds, counting occurrences,
and is resolved the first time a detector finds the condition gone. That
is what makes the admin alert honest: sent once, when the incident opens,
to ADMIN_ALERT_EMAIL, never again for the same incident.

`run` is called by the worker every ten minutes and, throttled to once in
five, by the unauthenticated /health endpoint -- the one place that keeps
running when the worker does not, which is the one case WORKER_SILENT is
for.
"""

from __future__ import annotations

import datetime as dt
import threading
import time
from dataclasses import dataclass, field

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.logging import get_logger
from app.models.enums import IncidentKind, Severity
from app.models.monitoring import Incident, JobRun, LlmCallLog
from app.models.source import Source

log = get_logger("incidents")

SOURCE_DOWN_HOURS = 24
SOURCE_NEVER_OK_FAILURES = 3
LLM_BUDGET_WINDOW_MINUTES = 60
LLM_BUDGET_COMPONENT = "llm-daily-budget"
WORKER_SILENT_SECONDS = 15 * 60
WORKER_COMPONENT = "worker"
#: How often /health may run the detectors. Docker calls it every thirty
#: seconds; the questions do not change that fast.
HEALTH_CHECK_EVERY_SECONDS = 300


@dataclass
class Report:
    opened: list[Incident] = field(default_factory=list)
    touched: int = 0
    resolved: int = 0

    def summary_line(self) -> str:
        return f"{len(self.opened)} opened, {self.touched} still open, {self.resolved} resolved"


# -- the ledger --------------------------------------------------------------------


def open_incident(db: Session, kind: IncidentKind, component: str) -> Incident | None:
    return db.scalars(
        select(Incident).where(
            Incident.kind == kind, Incident.component == component, Incident.resolved_at.is_(None)
        )
    ).first()


def open_or_touch(
    db: Session,
    kind: IncidentKind,
    component: str,
    message: str,
    *,
    severity: Severity = Severity.WARNING,
    detail: dict | None = None,
    now: dt.datetime | None = None,
    report: Report | None = None,
) -> Incident:
    """One open incident per (kind, component). A second sighting counts
    rather than duplicates; the message is kept current."""
    now = now or dt.datetime.now(dt.UTC)
    row = open_incident(db, kind, component)
    if row is not None:
        row.occurrence_count = int(row.occurrence_count or 1) + 1
        row.message = message[:2000]
        row.detail = detail
        if report is not None:
            report.touched += 1
        return row
    row = Incident(
        kind=kind, severity=severity, component=component[:120], message=message[:2000],
        detail=detail, opened_at=now, occurrence_count=1,
    )
    db.add(row)
    db.flush()
    if report is not None:
        report.opened.append(row)
    log.warning("incident opened", extra={"kind": str(kind), "component": component})
    return row


def resolve_except(
    db: Session, kind: IncidentKind, keep: set[str], now: dt.datetime | None = None,
    report: Report | None = None,
) -> int:
    """Resolve every open incident of this kind whose component is not in
    `keep`. Returns how many."""
    now = now or dt.datetime.now(dt.UTC)
    rows = db.scalars(
        select(Incident).where(Incident.kind == kind, Incident.resolved_at.is_(None))
    ).all()
    count = 0
    for row in rows:
        if row.component in keep:
            continue
        row.resolved_at = now
        count += 1
        log.info("incident resolved", extra={"kind": str(kind), "component": row.component})
    if report is not None:
        report.resolved += count
    return count


# -- detectors ---------------------------------------------------------------------------


def _collecting():
    return or_(
        Source.enabled_override.is_(True),
        and_(Source.enabled_override.is_(None), Source.enabled.is_(True)),
    )


def failing_sources(db: Session, now: dt.datetime) -> list[Source]:
    """Sources failing for a day, as the docstring at the top defines it."""
    day_ago = now - dt.timedelta(hours=SOURCE_DOWN_HOURS)
    return list(
        db.scalars(
            select(Source).where(
                _collecting(),
                Source.consecutive_failures >= 1,
                Source.last_attempt_at.is_not(None),
                Source.last_attempt_at >= day_ago,
                or_(
                    Source.last_success_at < day_ago,
                    and_(
                        Source.last_success_at.is_(None),
                        Source.consecutive_failures >= SOURCE_NEVER_OK_FAILURES,
                    ),
                ),
            ).order_by(Source.slug)
        )
    )


def apply_source_incidents(
    db: Session, failing: list[Source], now: dt.datetime, report: Report
) -> None:
    keep: set[str] = set()
    for source in failing:
        keep.add(source.slug)
        since = source.last_success_at
        message = (
            f"{source.name} has not been collected successfully since "
            f"{since:%d %b %H:%M} UTC" if since else f"{source.name} has never been collected successfully"
        ) + f" ({source.consecutive_failures} failures in a row; last error: {(source.last_error or 'none')[:160]})"
        open_or_touch(
            db, IncidentKind.SOURCE_DOWN, source.slug, message,
            severity=Severity.WARNING,
            detail={"status": str(source.status), "http_status": source.last_http_status},
            now=now, report=report,
        )
    resolve_except(db, IncidentKind.SOURCE_DOWN, keep, now, report)


def daily_budget_refusals(db: Session, now: dt.datetime) -> list[LlmCallLog]:
    """Calls the providers refused for the day's allowance, in the window."""
    since = now - dt.timedelta(minutes=LLM_BUDGET_WINDOW_MINUTES)
    rows = db.scalars(
        select(LlmCallLog).where(
            LlmCallLog.started_at >= since, LlmCallLog.rate_limited.is_(True)
        ).order_by(LlmCallLog.started_at.desc()).limit(200)
    ).all()
    return [row for row in rows if is_daily_limit_error(row.error)]


def is_daily_limit_error(error: str | None) -> bool:
    text = (error or "").lower()
    return "per day" in text or "(tpd)" in text or "(rpd)" in text or "quota" in text


def apply_budget_incident(
    db: Session, refusals: list[LlmCallLog], now: dt.datetime, report: Report
) -> None:
    if refusals:
        models = sorted({row.model for row in refusals if row.model})
        open_or_touch(
            db, IncidentKind.GROQ_FAILING, LLM_BUDGET_COMPONENT,
            f"The day's model allowance is spent: {len(refusals)} call(s) refused for the daily "
            f"limit in the last {LLM_BUDGET_WINDOW_MINUTES} minutes ({', '.join(models) or 'model unknown'}). "
            "Analysis waits for the day to turn.",
            severity=Severity.WARNING, detail={"models": models, "refusals": len(refusals)},
            now=now, report=report,
        )
    else:
        resolve_component(db, IncidentKind.GROQ_FAILING, LLM_BUDGET_COMPONENT, now, report)


def resolve_component(
    db: Session, kind: IncidentKind, component: str, now: dt.datetime, report: Report | None = None
) -> int:
    row = open_incident(db, kind, component)
    if row is None:
        return 0
    row.resolved_at = now
    if report is not None:
        report.resolved += 1
    log.info("incident resolved", extra={"kind": str(kind), "component": component})
    return 1


def last_job_started(db: Session) -> dt.datetime | None:
    last = db.scalar(select(func.max(JobRun.started_at)))
    if last is not None and last.tzinfo is None:
        last = last.replace(tzinfo=dt.UTC)
    return last


def apply_worker_incident(
    db: Session, last: dt.datetime | None, now: dt.datetime, report: Report
) -> None:
    silent = last is None or (now - last).total_seconds() > WORKER_SILENT_SECONDS
    if silent:
        message = (
            "The worker has never recorded a job run: is `python -m app.worker` running?"
            if last is None
            else f"The worker last started a job {int((now - last).total_seconds() // 60)} minutes ago. "
                 "Nothing is being collected, analysed or sent until it is back."
        )
        open_or_touch(
            db, IncidentKind.WORKER_SILENT, WORKER_COMPONENT, message,
            severity=Severity.CRITICAL,
            detail={"last_job_started_at": last.isoformat() if last else None},
            now=now, report=report,
        )
    else:
        resolve_component(db, IncidentKind.WORKER_SILENT, WORKER_COMPONENT, now, report)


# -- the admin alert ----------------------------------------------------------------------


def notify(db: Session, incident: Incident, provider=None) -> bool:
    """Email the admin once per incident. Returns whether it was sent."""
    settings = get_settings()
    to = (settings.admin_alert_email or "").strip()
    if not to or incident.notified_at is not None:
        return False
    try:
        from app.email import get_provider
        from app.email.base import EmailMessage

        provider = provider or get_provider()
        if not getattr(provider, "configured", True):
            return False
        subject = f"[MarketGrind] {incident.kind.value.replace('_', ' ')}: {incident.component}"
        text = (
            f"{incident.message}\n\nOpened {incident.opened_at:%Y-%m-%d %H:%M} UTC. "
            "This is sent once per incident; the admin health page shows when it clears."
        )
        html = f"<p>{incident.message}</p><p>Opened {incident.opened_at:%Y-%m-%d %H:%M} UTC.</p>"
        result = provider.send(EmailMessage(to=to, subject=subject, html=html, text=text))
        if getattr(result, "ok", False):
            incident.notified_at = dt.datetime.now(dt.UTC)
            return True
        log.warning("admin alert not sent", extra={"detail": str(getattr(result, "error", ""))[:200]})
    except Exception as exc:  # noqa: BLE001 -- an alert must never break a detector
        log.warning("admin alert failed", extra={"detail": f"{type(exc).__name__}: {exc}"[:200]})
    return False


# -- running them --------------------------------------------------------------------------


def run(db: Session, now: dt.datetime | None = None, provider=None) -> Report:
    """Every detector, then one alert per newly opened incident."""
    now = now or dt.datetime.now(dt.UTC)
    report = Report()
    apply_source_incidents(db, failing_sources(db, now), now, report)
    apply_budget_incident(db, daily_budget_refusals(db, now), now, report)
    apply_worker_incident(db, last_job_started(db), now, report)
    db.commit()
    for incident in report.opened:
        notify(db, incident, provider)
    db.commit()
    log.info("incident detectors finished", extra={"result": report.summary_line()})
    return report


_health_lock = threading.Lock()
#: When the detectors last ran from /health, on the monotonic clock; None
#: until the first run. It was 0.0, and time.monotonic() counts from an
#: arbitrary point (on Windows, roughly since boot), so on a machine or
#: container up for under five minutes the first calls were skipped.
_health_last_run: float | None = None


def run_from_health_check() -> None:
    """The detectors from the web process, at most once in five minutes,
    never raising: /health must answer whatever happens here. The first
    call after a start always runs."""
    global _health_last_run
    with _health_lock:
        now = time.monotonic()
        if _health_last_run is not None and now - _health_last_run < HEALTH_CHECK_EVERY_SECONDS:
            return
        _health_last_run = now
    try:
        from app.db import session_scope

        with session_scope() as db:
            run(db)
    except Exception as exc:  # noqa: BLE001
        log.warning("incident check from /health failed", extra={"detail": f"{type(exc).__name__}: {exc}"[:200]})

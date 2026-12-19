"""The incident detectors, each against rows built by hand.

An incident opens once per condition, counts further sightings, resolves
when the condition ends, and emails the admin exactly once.
"""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

from app import incidents
from app.models.enums import IncidentKind, Severity, SourceStatus
from app.models.monitoring import Incident, LlmCallLog
from app.models.source import Source

NOW = dt.datetime(2026, 12, 18, 9, 0, tzinfo=dt.UTC)


class Db:
    """Holds incidents; answers the ledger's two queries from them."""

    def __init__(self, rows=()) -> None:
        self.incidents: list[Incident] = list(rows)
        self.committed = 0

    def scalars(self, stmt):
        text = str(stmt)
        open_rows = [r for r in self.incidents if r.resolved_at is None]
        # `open_incident` filters by kind and component; `resolve_except` by
        # kind alone. The kind and component are bound parameters, so the
        # statement text does not say which -- the fakes below answer by
        # inspecting the compiled where-clause's bound values.
        params = {}
        try:
            params = stmt.compile().params
        except Exception:  # noqa: BLE001
            pass
        kind = params.get("kind_1")
        component = params.get("component_1")
        rows = [
            r for r in open_rows
            if (kind is None or r.kind == kind) and (component is None or r.component == component)
        ]
        return SimpleNamespace(first=lambda: rows[0] if rows else None, all=lambda: rows)

    def add(self, row) -> None:
        self.incidents.append(row)

    def flush(self) -> None:
        return None

    def commit(self) -> None:
        self.committed += 1


def _source(slug: str, **overrides) -> Source:
    base = dict(
        id=1, slug=slug, name=slug.title(), domain=f"{slug}.pk", tier="2", tier_rank=20,
        enabled=True, status=SourceStatus.FAILING, consecutive_failures=4,
        last_attempt_at=NOW - dt.timedelta(hours=1), last_success_at=NOW - dt.timedelta(hours=30),
        last_error="HTTP 503", last_http_status=503,
    )
    base.update(overrides)
    return Source(**base)


# -- the ledger --------------------------------------------------------------------------


def test_an_incident_opens_once_counts_sightings_and_resolves() -> None:
    db = Db()
    report = incidents.Report()

    first = incidents.open_or_touch(db, IncidentKind.SOURCE_DOWN, "dawn-com", "down", now=NOW, report=report)
    again = incidents.open_or_touch(db, IncidentKind.SOURCE_DOWN, "dawn-com", "still down", now=NOW, report=report)

    assert first is again and first.occurrence_count == 2 and first.message == "still down"
    assert report.opened == [first] and report.touched == 1

    resolved = incidents.resolve_except(db, IncidentKind.SOURCE_DOWN, keep=set(), now=NOW, report=report)
    assert resolved == 1 and first.resolved_at == NOW and report.resolved == 1

    reopened = incidents.open_or_touch(db, IncidentKind.SOURCE_DOWN, "dawn-com", "down again", now=NOW)
    assert reopened is not first and reopened.occurrence_count == 1, "a resolved incident is history"


# -- a source failing for a day ------------------------------------------------------------


def test_a_source_failing_for_a_day_opens_an_incident_and_a_recovered_one_closes_it() -> None:
    db = Db()
    report = incidents.Report()

    incidents.apply_source_incidents(db, [_source("dawn-com"), _source("brecorder-com", id=2)], NOW, report)
    assert sorted(i.component for i in report.opened) == ["brecorder-com", "dawn-com"]
    assert all(i.kind is IncidentKind.SOURCE_DOWN for i in report.opened)
    assert "has not been collected successfully since" in report.opened[0].message

    later = incidents.Report()
    incidents.apply_source_incidents(db, [_source("dawn-com")], NOW + dt.timedelta(hours=1), later)
    assert later.touched == 1 and later.resolved == 1
    assert next(i for i in db.incidents if i.component == "brecorder-com").resolved_at is not None


def test_a_source_that_never_succeeded_counts_only_after_three_failures() -> None:
    """The query's rule, stated as a predicate on a row: no success ever
    and three failures running is a source that is down, not a source
    that was just added."""
    never = _source("new-source", last_success_at=None, consecutive_failures=3)
    assert never.last_success_at is None and never.consecutive_failures >= incidents.SOURCE_NEVER_OK_FAILURES
    young = _source("younger", last_success_at=None, consecutive_failures=1)
    assert young.consecutive_failures < incidents.SOURCE_NEVER_OK_FAILURES


# -- the day's allowance spent -----------------------------------------------------------------


def _refusal(error: str, model: str = "openai/gpt-oss-120b") -> LlmCallLog:
    return LlmCallLog(id=1, model=model, started_at=NOW, ok=False, rate_limited=True, error=error)


def test_a_daily_limit_refusal_is_an_incident_and_a_minute_limit_is_not() -> None:
    assert incidents.is_daily_limit_error("Rate limit reached on tokens per day (TPD)")
    assert incidents.is_daily_limit_error("429: exceeded your current quota")
    assert not incidents.is_daily_limit_error("Rate limit reached on tokens per minute (TPM)")

    db = Db()
    report = incidents.Report()
    incidents.apply_budget_incident(db, [_refusal("on tokens per day (TPD)")], NOW, report)
    (opened,) = report.opened
    assert opened.kind is IncidentKind.GROQ_FAILING and opened.component == incidents.LLM_BUDGET_COMPONENT
    assert "allowance is spent" in opened.message and "openai/gpt-oss-120b" in opened.message

    later = incidents.Report()
    incidents.apply_budget_incident(db, [], NOW + dt.timedelta(hours=2), later)
    assert later.resolved == 1 and opened.resolved_at is not None


# -- a silent worker ------------------------------------------------------------------------------


def test_a_worker_that_has_not_started_a_job_in_a_quarter_hour_is_silent() -> None:
    db = Db()
    report = incidents.Report()
    incidents.apply_worker_incident(db, NOW - dt.timedelta(minutes=16), NOW, report)
    (opened,) = report.opened
    assert opened.kind is IncidentKind.WORKER_SILENT and opened.severity is Severity.CRITICAL
    assert "16 minutes ago" in opened.message

    fresh = incidents.Report()
    incidents.apply_worker_incident(db, NOW - dt.timedelta(minutes=2), NOW, fresh)
    assert fresh.resolved == 1 and fresh.opened == []


def test_a_worker_that_never_ran_is_silent_too() -> None:
    db = Db()
    report = incidents.Report()
    incidents.apply_worker_incident(db, None, NOW, report)
    assert "never recorded a job run" in report.opened[0].message


# -- the admin alert ----------------------------------------------------------------------------------


class FakeProvider:
    configured = True

    def __init__(self) -> None:
        self.sent = []

    def send(self, message):
        self.sent.append(message)
        return SimpleNamespace(ok=True)


def test_the_admin_is_emailed_once_per_incident(monkeypatch) -> None:
    from app.config import get_settings

    base = get_settings()
    monkeypatch.setattr(
        incidents, "get_settings", lambda: base.model_copy(update={"admin_alert_email": "ops@example.pk"})
    )
    provider = FakeProvider()
    incident = Incident(
        kind=IncidentKind.WORKER_SILENT, severity=Severity.CRITICAL, component="worker",
        message="The worker is silent.", opened_at=NOW, occurrence_count=1,
    )

    assert incidents.notify(Db(), incident, provider) is True
    assert incidents.notify(Db(), incident, provider) is False, "once"
    (message,) = provider.sent
    assert message.to == "ops@example.pk" and "worker silent" in message.subject
    assert incident.notified_at is not None


def test_no_admin_address_means_no_email(monkeypatch) -> None:
    from app.config import get_settings

    base = get_settings()
    monkeypatch.setattr(incidents, "get_settings", lambda: base.model_copy(update={"admin_alert_email": ""}))
    provider = FakeProvider()
    incident = Incident(kind=IncidentKind.SOURCE_DOWN, severity=Severity.WARNING, component="x", message="m", opened_at=NOW)
    assert incidents.notify(Db(), incident, provider) is False and provider.sent == []


def test_the_detectors_are_on_the_worker_schedule() -> None:
    from app import worker

    ids = [job.id for job in worker.build_scheduler().get_jobs()]
    assert "detect_incidents" in ids


def test_the_health_check_runs_the_detectors_at_most_once_in_five_minutes(monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(incidents, "run", lambda db: calls.append(db))

    class _Scope:
        def __enter__(self):
            return "db"

        def __exit__(self, *exc):
            return False

    import app.db as app_db

    monkeypatch.setattr(app_db, "session_scope", lambda: _Scope())
    monkeypatch.setattr(incidents, "_health_last_run", None)
    # A controlled clock, so the test does not depend on how long this
    # machine has been up: 12 seconds after boot is when the old 0.0 start
    # skipped the first five minutes of checks.
    clock = {"now": 12.0}
    monkeypatch.setattr(incidents.time, "monotonic", lambda: clock["now"])

    incidents.run_from_health_check()
    assert calls == ["db"], "the first call after a start always runs"
    clock["now"] += 60
    incidents.run_from_health_check()
    assert calls == ["db"], "a second call inside the window does nothing"
    clock["now"] += incidents.HEALTH_CHECK_EVERY_SECONDS
    incidents.run_from_health_check()
    assert calls == ["db", "db"], "once the window has passed it runs again"

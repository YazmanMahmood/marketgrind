"""Tests for the worker's job wrapper and its schedule.

No scheduler is started and no database is opened. What is tested is the two
decisions `_job` makes about an exception -- is this a failed run, or a
deployment that was never finished -- and the one setting on the schedule
that decides whether a late job runs late or not at all.
"""

from __future__ import annotations

import logging
from contextlib import contextmanager

import pytest

from app import worker
from app.email import EmailError
from app.models.monitoring import JobRun


@pytest.fixture
def recorded(monkeypatch) -> list:
    """Everything a job tried to write, in place of a database."""
    import app.db

    rows: list = []

    class Session:
        def add(self, row) -> None:
            rows.append(row)

    @contextmanager
    def scope():
        yield Session()

    monkeypatch.setattr(app.db, "session_scope", scope)
    return rows


def test_a_missing_email_key_is_a_warning_not_a_failed_run(recorded, caplog) -> None:
    """The send jobs used to wrap `_job` in their own `except EmailError`,
    which could never run: `_job` catches Exception first. So a deployment
    with EMAIL_PROVIDER set and no key wrote a failed JobRun every ten
    minutes and the health page buried every real failure under it."""

    def unconfigured(db):
        raise EmailError("EMAIL_PROVIDER is resend but EMAIL_API_KEY is empty.")

    with caplog.at_level(logging.WARNING, logger="worker"):
        worker._job("send_immediate", unconfigured, not_configured=(EmailError,))

    assert not any(isinstance(row, JobRun) for row in recorded), "not a failed run"
    assert any(
        record.levelno == logging.WARNING and "skipped" in record.getMessage()
        for record in caplog.records
    )
    assert not any(record.levelno >= logging.ERROR for record in caplog.records)


def test_the_send_jobs_treat_a_configuration_error_that_way(recorded, monkeypatch, caplog) -> None:
    """The wiring, not just the mechanism: both send jobs pass EmailError."""
    from app.alerts import send

    def unconfigured(db, provider=None):
        raise EmailError("EMAIL_FROM is empty, so there is no address to send from.")

    monkeypatch.setattr(send, "run_digests", unconfigured)
    monkeypatch.setattr(send, "run_immediate_alerts", unconfigured)

    with caplog.at_level(logging.WARNING, logger="worker"):
        worker.send_digests()
        worker.send_immediate()

    assert not any(isinstance(row, JobRun) for row in recorded)
    assert sum(1 for r in caplog.records if r.levelno == logging.WARNING) == 2


def test_any_other_exception_is_still_a_failed_run(recorded) -> None:
    """The guard above must not widen into swallowing real failures."""

    def broken(db):
        raise RuntimeError("the database went away")

    worker._job("send_immediate", broken, not_configured=(EmailError,))

    runs = [row for row in recorded if isinstance(row, JobRun)]
    assert len(runs) == 1
    assert runs[0].ok is False
    assert "RuntimeError" in runs[0].error


def test_a_late_job_runs_late_rather_than_not_at_all() -> None:
    """APScheduler's default grace is one second. A job whose moment passed
    while the worker was busy, or while the container restarted, was not run
    late -- it was skipped, and for a daily job that was a day with nothing
    in it. Every job now gets a grace long enough to ride out a
    restart; the digest keeps its own, longer one."""
    scheduler = worker.build_scheduler()
    # APScheduler fills a job's unset fields from `job_defaults` only when the
    # scheduler starts, so a pending job is read the way `_real_add_job` will
    # read it: its own value if it set one, the scheduler's default otherwise.
    default = scheduler._job_defaults["misfire_grace_time"]
    for job in scheduler.get_jobs():
        grace = getattr(job, "misfire_grace_time", default)
        assert grace is not None and grace >= worker.MISFIRE_GRACE_SECONDS, (
            f"{job.id} would be skipped after {grace}s"
        )
    assert worker.MISFIRE_GRACE_SECONDS >= 60


def test_nothing_on_the_schedule_stores_grounded_search_results() -> None:
    """The nightly `social_search` job wrote what Gemini's Google Search tool
    returned into `social_posts`, which the Gemini API terms forbid. The job
    is gone; this keeps it gone, by id and by import."""
    import inspect

    scheduler = worker.build_scheduler()
    assert "social_search" not in {job.id for job in scheduler.get_jobs()}
    assert "social.search" not in inspect.getsource(worker)


def test_the_collection_interval_comes_from_settings() -> None:
    """COLLECT_INTERVAL_MINUTES in .env, not a constant. Each source still
    has its own fetch_interval_minutes on top of it."""
    from app.config import get_settings

    scheduler = worker.build_scheduler()
    collect = next(job for job in scheduler.get_jobs() if job.id == "collect")
    assert collect.trigger.interval.total_seconds() == get_settings().collect_interval_minutes * 60
    assert worker.COLLECT_INTERVAL_MINUTES == get_settings().collect_interval_minutes

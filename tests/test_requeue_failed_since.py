"""`requeue-failed-since` (app/cli.py): re-queue analysis failures since a deploy."""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
from types import SimpleNamespace

from sqlalchemy.dialects import postgresql

from app import cli
from app.models.enums import AnalysisStatus


def _sql(since) -> str:
    query = cli.requeue_failed_query(since)
    return str(query.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))


def test_the_query_takes_failures_and_failed_attempts_since_the_deploy_only() -> None:
    sql = _sql(dt.datetime(2026, 12, 18, 16, 55, 32, tzinfo=dt.UTC))
    assert "articles.updated_at >= '2026-12-18 16:55:32+00:00'" in sql
    assert "articles.analysis_status = 'FAILED'" in sql
    assert "articles.analysis_status = 'PENDING' AND articles.analysis_attempts > 0" in sql
    assert "DONE" not in sql and "SKIPPED" not in sql


def test_the_default_is_the_stage1_commit_time() -> None:
    assert dt.datetime.fromisoformat(cli.STAGE1_COMMITTED_AT) == dt.datetime(
        2026, 12, 18, 21, 55, 32, tzinfo=dt.timezone(dt.timedelta(hours=5))
    )


def _run(monkeypatch, rows, **flags):
    class _Db:
        def scalars(self, _query):
            return SimpleNamespace(all=lambda: rows)

    @contextlib.contextmanager
    def scope():
        yield _Db()

    import app.db

    monkeypatch.setattr(app.db, "session_scope", scope)
    args = argparse.Namespace(since=flags.get("since", cli.STAGE1_COMMITTED_AT), dry_run=flags.get("dry_run", False))
    return cli.cmd_requeue_failed_since(args)


def _rows():
    return [
        SimpleNamespace(id=1, title="a", analysis_status=AnalysisStatus.FAILED, analysis_attempts=3),
        SimpleNamespace(id=2, title="b", analysis_status=AnalysisStatus.PENDING, analysis_attempts=1),
    ]


def test_a_dry_run_prints_the_count_and_changes_nothing(monkeypatch, capsys) -> None:
    rows = _rows()
    assert _run(monkeypatch, rows, dry_run=True) == 0
    out = capsys.readouterr().out
    assert "2 article(s) failed analysis" in out and "1 marked failed, 1 pending" in out and "Dry run" in out
    assert [(r.analysis_status, r.analysis_attempts) for r in rows] == [
        (AnalysisStatus.FAILED, 3),
        (AnalysisStatus.PENDING, 1),
    ]


def test_a_real_run_makes_them_pending_at_zero_attempts(monkeypatch, capsys) -> None:
    rows = _rows()
    assert _run(monkeypatch, rows) == 0
    assert all(r.analysis_status is AnalysisStatus.PENDING and r.analysis_attempts == 0 for r in rows)
    assert "Re-queued 2 article(s)" in capsys.readouterr().out


def test_a_bad_date_is_refused(monkeypatch) -> None:
    assert _run(monkeypatch, _rows(), since="yesterday") == 2

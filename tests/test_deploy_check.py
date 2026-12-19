"""The post-deploy checklist (app/deploy_check.py, scripts/deploy-check.sh)."""

from __future__ import annotations

import datetime as dt
import pathlib
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from app import deploy_check as dc

DEPLOYED = dt.datetime(2026, 12, 19, 10, 0, tzinfo=dt.UTC)


class _Db:
    def __init__(self, scalar=None, rows=()):
        self._scalar, self._rows, self.rolled_back = scalar, list(rows), 0

    def scalar(self, _query):
        return self._scalar

    def scalars(self, _query):
        return SimpleNamespace(all=lambda: self._rows)

    def rollback(self):
        self.rolled_back += 1


def test_a_priced_article_passes_waits_then_fails() -> None:
    assert dc.priced_article_analysed(_Db(scalar=3), DEPLOYED, DEPLOYED + dt.timedelta(minutes=30)).status == dc.PASS
    assert dc.priced_article_analysed(_Db(scalar=0), DEPLOYED, DEPLOYED + dt.timedelta(minutes=30)).status == dc.WAIT
    late = dc.priced_article_analysed(_Db(scalar=0), DEPLOYED, DEPLOYED + dt.timedelta(hours=3))
    assert late.status == dc.FAIL and "180 min" in late.detail


def test_incidents_and_requeue_fail_when_anything_is_left() -> None:
    assert dc.new_incidents(_Db(rows=[]), DEPLOYED).status == dc.PASS
    open_one = SimpleNamespace(component="collector", message="Source failing for an hour")
    assert dc.new_incidents(_Db(rows=[open_one]), DEPLOYED).status == dc.FAIL
    assert dc.requeue_count(_Db(rows=[])).status == dc.PASS
    assert dc.requeue_count(_Db(rows=[object(), object()])).detail.startswith("2 article(s)")


def test_a_crashing_check_is_a_failure_not_an_abort(monkeypatch) -> None:
    def boom(db):
        raise RuntimeError("boom")

    monkeypatch.setattr(dc, "prices_page", boom)
    db = _Db(scalar=1, rows=[])
    results = dc.run(db, DEPLOYED, now=DEPLOYED + dt.timedelta(minutes=5))
    assert [r.status for r in results] == [dc.FAIL, dc.PASS, dc.PASS, dc.PASS]
    assert "RuntimeError: boom" in results[0].detail and db.rolled_back == 1


def test_exit_codes_say_fail_wait_or_pass() -> None:
    p, w, f = (dc.Result(s, "x", "") for s in (dc.PASS, dc.WAIT, dc.FAIL))
    assert dc.exit_code([p, p]) == 0
    assert dc.exit_code([p, w]) == 3
    assert dc.exit_code([w, f]) == 1


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_the_shell_script_parses_and_refuses_no_argument() -> None:
    script = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "deploy-check.sh"
    assert subprocess.run(["bash", "-n", str(script)], capture_output=True).returncode == 0
    run = subprocess.run(["bash", str(script)], capture_output=True, text=True)
    assert run.returncode == 2 and "usage" in run.stderr

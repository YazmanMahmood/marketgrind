"""The post-deploy checklist that runs inside the app container.

Run by scripts/deploy-check.sh, which adds the checks that need the other
containers (the worker's heartbeat, the web server). Each check prints one
line, PASS, FAIL or WAIT, and the exit code is 1 if anything failed, 3 if
something is still waiting and nothing failed, else 0.

    python -m app.deploy_check --since 2026-12-19T10:00:00+00:00

`--since` is when the deploy finished (UTC). WAIT means "not yet, and not
late": a new article with a price figure needs a source to publish one and
a collection cycle to fetch it, so that check waits up to ANALYSIS_GRACE
before calling it a failure. Read-only: nothing here writes.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from dataclasses import dataclass

ANALYSIS_GRACE = dt.timedelta(hours=2)
PASS, FAIL, WAIT = "PASS", "FAIL", "WAIT"


@dataclass
class Result:
    status: str
    name: str
    detail: str

    def line(self) -> str:
        return f"{self.status:<4}  {self.name:<38} {self.detail}"


def prices_page(db) -> Result:
    """The Prices page's API answers for a real reader, through the whole route."""
    from fastapi.testclient import TestClient
    from sqlalchemy import select

    from app.api.v1.deps import require_api_user
    from app.main import app
    from app.models.user import BusinessProfile, User

    reader = db.scalar(
        select(User).join(BusinessProfile, BusinessProfile.user_id == User.id).where(User.is_active.is_(True)).limit(1)
    )
    if reader is None:
        return Result(WAIT, "Prices page loads", "no active reader with a profile to load it as")
    app.dependency_overrides[require_api_user] = lambda: reader
    try:
        response = TestClient(app).get("/api/v1/facts?limit=5")
    finally:
        app.dependency_overrides.pop(require_api_user, None)
    if response.status_code == 200:
        return Result(PASS, "Prices page loads", f"/api/v1/facts answered 200 for user {reader.id}")
    return Result(FAIL, "Prices page loads", f"/api/v1/facts answered {response.status_code}")


def priced_article_analysed(db, since: dt.datetime, now: dt.datetime) -> Result:
    """A new article with a price figure has been analysed since the deploy."""
    from sqlalchemy import func, select

    from app.models.content import Article, ExtractedFact
    from app.models.enums import AnalysisStatus

    count = db.scalar(
        select(func.count(func.distinct(Article.id)))
        .join(ExtractedFact, ExtractedFact.article_id == Article.id)
        .where(Article.analysis_status == AnalysisStatus.DONE, Article.analysed_at >= since)
    ) or 0
    name = "a new priced article was analysed"
    if count:
        return Result(PASS, name, f"{count} since the deploy")
    minutes = int((now - since).total_seconds() // 60)
    if now - since < ANALYSIS_GRACE:
        limit = int(ANALYSIS_GRACE.total_seconds() // 60)
        return Result(WAIT, name, f"none yet, {minutes} min after the deploy (fails after {limit})")
    return Result(FAIL, name, f"none in the {minutes} min since the deploy")


def new_incidents(db, since: dt.datetime) -> Result:
    from sqlalchemy import select

    from app.models.monitoring import Incident

    rows = db.scalars(
        select(Incident).where(Incident.opened_at >= since, Incident.resolved_at.is_(None)).limit(5)
    ).all()
    if not rows:
        return Result(PASS, "no new open incidents", "none opened since the deploy")
    named = "; ".join(f"{row.component}: {row.message[:60]}" for row in rows)
    return Result(FAIL, "no new open incidents", f"{len(rows)} open: {named}")


def requeue_count(db) -> Result:
    """Nothing is left failed since the Stage 1 deploy window began."""
    from app.cli import STAGE1_COMMITTED_AT, requeue_failed_query

    rows = db.scalars(requeue_failed_query(dt.datetime.fromisoformat(STAGE1_COMMITTED_AT))).all()
    if not rows:
        return Result(PASS, "requeue count is zero", "no analysis failures left since 981ca0f")
    return Result(FAIL, "requeue count is zero", f"{len(rows)} article(s); see requeue-failed-since --dry-run")


CHECKS = ("prices_page", "priced_article_analysed", "new_incidents", "requeue_count")


def run(db, since: dt.datetime, now: dt.datetime | None = None) -> list[Result]:
    now = now or dt.datetime.now(dt.UTC)
    calls = {
        "prices_page": lambda: prices_page(db),
        "priced_article_analysed": lambda: priced_article_analysed(db, since, now),
        "new_incidents": lambda: new_incidents(db, since),
        "requeue_count": lambda: requeue_count(db),
    }
    results: list[Result] = []
    for name in CHECKS:
        try:
            results.append(calls[name]())
        except Exception as exc:  # noqa: BLE001 -- a check that crashes is a failure, not an abort
            db.rollback()
            results.append(Result(FAIL, name.replace("_", " "), f"{type(exc).__name__}: {exc}"[:160]))
    return results


def exit_code(results: list[Result]) -> int:
    if any(r.status == FAIL for r in results):
        return 1
    if any(r.status == WAIT for r in results):
        return 3
    return 0


def main(argv: list[str] | None = None) -> int:
    from app.db import session_scope

    parser = argparse.ArgumentParser(description="Post-deploy checks that run inside the app container.")
    parser.add_argument("--since", required=True, help="when the deploy finished, ISO 8601")
    args = parser.parse_args(argv)
    since = dt.datetime.fromisoformat(args.since)
    if since.tzinfo is None:
        since = since.replace(tzinfo=dt.UTC)
    with session_scope() as db:
        results = run(db, since)
        db.rollback()  # read-only: never commit anything a check touched
    for result in results:
        print(result.line(), flush=True)
    return exit_code(results)


if __name__ == "__main__":
    sys.exit(main())

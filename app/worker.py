"""The background worker.

Runs in its own container. Everything on a schedule lives here: collecting
from sources, running analysis, sending the daily digest. Phase 0 registers
only the heartbeat, which is what proves the worker is alive.

Started by:  python -m app.worker
"""

from __future__ import annotations

import datetime as dt
import os
import signal
import sys
from pathlib import Path

from apscheduler.schedulers.blocking import BlockingScheduler

from app.config import get_settings
from app.db import check_connection
from app.logging import configure_logging, get_logger

settings = get_settings()
log = get_logger("worker")

# The worker touches this file every minute. Docker's healthcheck checks how
# old it is, which is a real liveness signal: a scheduler that has deadlocked
# stops writing it even though the process is still running. Phase 4 moves the
# same heartbeat into the database so the admin page can show it too.
HEARTBEAT_FILE = Path(os.environ.get("HEARTBEAT_FILE", "/tmp/marketgrind-worker-heartbeat"))
HEARTBEAT_INTERVAL_SECONDS = 60

# How often a collection pass runs. Each individual source has its own interval
# on top of this (a regulator every two hours, a newspaper every thirty
# minutes), so this is just how often we check whether anything is due.
COLLECT_INTERVAL_MINUTES = 15


def heartbeat() -> None:
    HEARTBEAT_FILE.write_text(dt.datetime.now(dt.UTC).isoformat(), encoding="utf-8")
    log.debug("heartbeat")


def collect() -> None:
    """Fetch every source that is due, and record the run.

    Wrapped so that a failure inside collection -- a database blip, a bug --
    is logged and the scheduler carries on. An exception escaping a job would
    leave the worker alive but silently no longer collecting.
    """
    from app.db import session_scope
    from app.models.monitoring import JobRun

    started = dt.datetime.now(dt.UTC)
    try:
        from app.sources.collector import run_collection, sync_sources

        with session_scope() as db:
            sync_sources(db)
        with session_scope() as db:
            stats = run_collection(db)
        with session_scope() as db:
            db.add(
                JobRun(
                    job_id="collect",
                    started_at=started,
                    finished_at=dt.datetime.now(dt.UTC),
                    ok=True,
                    items_processed=stats.items_new,
                )
            )
    except Exception as exc:
        log.error("collection job failed", extra={"detail": f"{type(exc).__name__}: {exc}"[:300]})
        try:
            with session_scope() as db:
                db.add(
                    JobRun(
                        job_id="collect",
                        started_at=started,
                        finished_at=dt.datetime.now(dt.UTC),
                        ok=False,
                        error=f"{type(exc).__name__}: {exc}"[:1000],
                    )
                )
        except Exception:
            # The database is the thing that is broken. The stdout log above
            # is the record; do not mask it with a second failure.
            pass


def build_scheduler() -> BlockingScheduler:
    scheduler = BlockingScheduler(timezone=settings.tz)
    scheduler.add_job(
        heartbeat,
        trigger="interval",
        seconds=HEARTBEAT_INTERVAL_SECONDS,
        id="heartbeat",
        name="Worker heartbeat",
        # If the machine was asleep and three runs were missed, run once and
        # move on rather than firing three times in a row.
        coalesce=True,
        max_instances=1,
        next_run_time=dt.datetime.now(settings.tz),
    )
    scheduler.add_job(
        collect,
        trigger="interval",
        minutes=COLLECT_INTERVAL_MINUTES,
        id="collect",
        name="Collect sources",
        coalesce=True,
        # Never two collection runs at once: they would fight over the same
        # sources and double the load we put on publishers.
        max_instances=1,
        # Start one minute in, so a restart does not immediately hammer every
        # source before the database connection has settled.
        next_run_time=dt.datetime.now(settings.tz) + dt.timedelta(minutes=1),
    )
    # Phase 3 adds: analyse_pending. Phase 6 adds: send_daily_digest.
    # Phase 9 adds: detect_incidents.
    return scheduler


def main() -> int:
    configure_logging()
    log.info("worker starting", extra={"timezone": settings.timezone})

    ok, error = check_connection()
    if not ok:
        log.error("database unreachable at startup", extra={"db_error": error})

    scheduler = build_scheduler()

    def shutdown(signum, _frame):
        log.info("worker stopping", extra={"signal": signal.Signals(signum).name})
        scheduler.shutdown(wait=False)

    # Without these, `docker compose down` waits the full 10 second timeout and
    # then kills the container, and any job in flight dies mid-write.
    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)

    jobs = ", ".join(job.id for job in scheduler.get_jobs()) or "none"
    log.info("scheduler ready", extra={"jobs": jobs})
    scheduler.start()
    return 0


if __name__ == "__main__":
    sys.exit(main())

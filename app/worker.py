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


def heartbeat() -> None:
    HEARTBEAT_FILE.write_text(dt.datetime.now(dt.UTC).isoformat(), encoding="utf-8")
    log.debug("heartbeat")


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
    # Phase 2 adds: collect_sources. Phase 3 adds: analyse_pending.
    # Phase 6 adds: send_daily_digest. Phase 9 adds: detect_incidents.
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

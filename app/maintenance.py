"""Throwing away what nobody will read again.

The worker writes a row for every job run, every fetch, every model call
and every analysis pass. Those rows are what the admin's health page is
built from, and a month of them is plenty for that. Nothing pruned them,
so the tables only grew: three and a half thousand job rows a day, a
fetch log row per source per quarter hour, model responses of four
thousand characters each. A year in, the health page would be reading
through a million rows to say "fine".

One pass a day, oldest first, in batches the database can delete without
holding a lock across the whole table.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.logging import get_logger

log = get_logger("maintenance")

#: How long the operational logs are kept. The health page shows a week;
#: a month leaves room to look back at a problem after the fact.
RETENTION_DAYS = 30

#: Rows deleted per statement. Small enough that one delete does not hold
#: the table while the API is reading it.
BATCH = 5_000


def _delete_before(db: Session, model, column, cutoff: dt.datetime) -> int:
    removed = 0
    while True:
        ids = db.scalars(select(model.id).where(column < cutoff).limit(BATCH)).all()
        if not ids:
            return removed
        db.execute(delete(model).where(model.id.in_(ids)))
        db.commit()
        removed += len(ids)


def prune(db: Session, now: dt.datetime | None = None) -> int:
    """Drop operational rows older than the retention, and expired cache
    rows. Returns how many rows went."""
    from app.models.monitoring import JobRun, LlmCache, LlmCallLog, PipelineEvent
    from app.models.source import SourceFetchLog

    now = now or dt.datetime.now(dt.UTC)
    cutoff = now - dt.timedelta(days=RETENTION_DAYS)
    counts = {
        "job_runs": _delete_before(db, JobRun, JobRun.started_at, cutoff),
        "fetch_log": _delete_before(db, SourceFetchLog, SourceFetchLog.started_at, cutoff),
        "pipeline_events": _delete_before(db, PipelineEvent, PipelineEvent.occurred_at, cutoff),
        "llm_calls": _delete_before(db, LlmCallLog, LlmCallLog.started_at, cutoff),
        # A cached answer is only ever reused while it is fresh, so an
        # expired one is dead weight with a long payload attached.
        "llm_cache": _delete_before(db, LlmCache, LlmCache.expires_at, now),
    }
    total = sum(counts.values())
    log.info("pruned", extra={"removed": total, **counts})
    return total

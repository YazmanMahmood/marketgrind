"""When a story should make a brief go stale.

The market and competitive briefs are cached for fourteen days
(`llm.cached`), which is right for a page somebody reloads and wrong for
the morning a high-urgency story lands on the companies they watch or the
things they buy. So the matcher, when it writes such a match, forgets the
reader's two briefs; the next view regenerates them from the feed that
now includes the story.

Rate-limited to once per reader per six hours. Three urgent stories in one
morning are one reason to rewrite a brief, not three, and each rewrite is
two model calls. The stamp lives on the user row so it survives a restart.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy.orm import Session

from app.logging import get_logger
from app.models.enums import MatchReason, Urgency
from app.models.user import User

log = get_logger("refresh")

#: The reasons that say "this is about something of yours": a company you
#: track, a material you buy. A topic you follow is everybody's.
TRIGGER_REASONS = frozenset({MatchReason.COMPANY, MatchReason.DEPENDENCY})
TASKS = ("market_analysis", "competitive_analysis")
COOLDOWN = dt.timedelta(hours=6)


def should_invalidate(article, reason: MatchReason) -> bool:
    """High urgency, and matched on something the reader owns."""
    if reason not in TRIGGER_REASONS:
        return False
    return getattr(article, "effective_urgency", None) == Urgency.HIGH


def invalidate_for(db: Session, user_ids: list[int], now: dt.datetime | None = None) -> int:
    """Forget the briefs of these readers, each at most once in six hours.
    Returns how many readers' briefs were dropped."""
    from app.analysis import llm

    now = now or dt.datetime.now(dt.UTC)
    refreshed = 0
    for user_id in user_ids:
        user = db.get(User, user_id)
        if user is None:
            continue
        last = getattr(user, "briefs_invalidated_at", None)
        if last is not None:
            if last.tzinfo is None:
                last = last.replace(tzinfo=dt.UTC)
            if now - last < COOLDOWN:
                continue
        for task in TASKS:
            llm.invalidate(db, user_id, task)
        user.briefs_invalidated_at = now
        refreshed += 1
        log.info("briefs invalidated", extra={"user_id": user_id})
    if refreshed:
        db.commit()
    return refreshed

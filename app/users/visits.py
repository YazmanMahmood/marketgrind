"""When a reader was last here, for "New since your last visit".

A visit is a run of activity with no gap longer than `GAP`. The app calls
`record` on every page load; within a visit that only moves the end
forward, and after a gap the old visit becomes the previous one. `since`
is the line "new" is drawn at: everything matched after it is new to them.

Two columns rather than one, so that the line does not move while the
reader is looking at it: refreshing the feed five minutes in still marks
the same items as new as the first load did.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy.orm import Session

#: How long a pause ends a visit. Half an hour is long enough that reading
#: an article in another tab does not count as leaving, and short enough
#: that coming back after lunch does.
GAP = dt.timedelta(minutes=30)


def since(user, now: dt.datetime | None = None) -> dt.datetime | None:
    """What counts as "new" for this reader right now, or None on a first visit.

    While a visit is ongoing (the last activity is within the gap), the
    line is the end of the visit before it. Once the gap has passed and the
    new visit has not been recorded yet, it is the end of the last one;
    both answers are the same moment, whichever request lands first.
    """
    now = now or dt.datetime.now(dt.UTC)
    last = getattr(user, "last_visit_at", None)
    if last is None:
        return None
    if now - last <= GAP:
        return getattr(user, "previous_visit_at", None)
    return last


def record(db: Session, user, now: dt.datetime | None = None) -> dt.datetime | None:
    """Note that the reader is here. Returns the line `since` now gives."""
    now = now or dt.datetime.now(dt.UTC)
    last = user.last_visit_at
    if last is None or now - last > GAP:
        user.previous_visit_at = last
    user.last_visit_at = now
    db.commit()
    return since(user, now)

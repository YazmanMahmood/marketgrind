"""Counting how often somebody may do a thing.

Three places need it. Sign-in and registration, where the limit is what
stands between a password and a script that tries ten thousand of them.
And the routes that spend a model call, where the limit is what stops one
account burning the day's quota that every reader shares.

A sliding window in memory, per process. That is enough for one API
process, which is how MarketGrind runs; a second process would count
separately, and halving the ceiling is a weaker limit, not a missing one.
Memory is bounded: a key with no recent hits is dropped the next time the
table is swept, and the table is swept whenever it grows past a size.
"""

from __future__ import annotations

import threading
import time
from collections import deque

#: Past this many tracked keys, expired ones are swept before adding more.
SWEEP_AT = 10_000


class SlidingWindow:
    """At most `limit` hits per key in any `window_seconds`."""

    def __init__(self, limit: int, window_seconds: float) -> None:
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _trim(self, key: str, now: float) -> deque[float]:
        hits = self._hits.setdefault(key, deque())
        cutoff = now - self.window
        while hits and hits[0] <= cutoff:
            hits.popleft()
        return hits

    def _sweep(self, now: float) -> None:
        cutoff = now - self.window
        for key in [key for key, hits in self._hits.items() if not hits or hits[-1] <= cutoff]:
            del self._hits[key]

    def allow(self, key: str) -> bool:
        """Record one hit and say whether it was within the limit."""
        now = time.monotonic()
        with self._lock:
            if len(self._hits) >= SWEEP_AT:
                self._sweep(now)
            hits = self._trim(key, now)
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            return True

    def remaining(self, key: str) -> int:
        now = time.monotonic()
        with self._lock:
            return max(0, self.limit - len(self._trim(key, now)))

    def clear(self, key: str) -> None:
        """Forget a key: a sign-in that succeeded should not count against
        the next honest mistake."""
        with self._lock:
            self._hits.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


#: Wrong passwords for one address from one place: ten in a quarter hour.
SIGN_IN_ATTEMPTS = SlidingWindow(limit=10, window_seconds=15 * 60)
#: Sign-in attempts from one address whatever the account: a script that
#: walks a list of emails is caught here.
SIGN_IN_BY_IP = SlidingWindow(limit=40, window_seconds=15 * 60)
#: New accounts from one address: five an hour.
REGISTRATIONS_BY_IP = SlidingWindow(limit=5, window_seconds=60 * 60)
#: Model calls one reader may start in a day. The brief, the two analyses,
#: the assistant and the suggestions are each a call; cached answers are
#: not asked again, so an ordinary day uses a handful of these.
MODEL_CALLS_BY_USER = SlidingWindow(limit=60, window_seconds=24 * 60 * 60)


def reset_all() -> None:
    """For tests."""
    for window in (SIGN_IN_ATTEMPTS, SIGN_IN_BY_IP, REGISTRATIONS_BY_IP, MODEL_CALLS_BY_USER):
        window.reset()

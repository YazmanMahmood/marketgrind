"""Keeping this process from arriving at a provider all at once.

This started as a private `_Pace` inside `groq_client.py`, stored on the
client instance. That placement quietly undid it. A `GroqClient` is cheap and
nothing forced callers to share one, so most of them wrote `GroqClient()` at
the point of use -- which meant each call got a brand new gate with a last-
call time of zero, and every one of them was free to go immediately. The
pacing worked only for the single shared client in `get_client()`, which is
not what the batch paths use.

So the gate is keyed by provider and lives for the life of the process. Two
`GroqClient` objects built a microsecond apart now wait on the same lock,
which is what the comment on `DEFAULT_MIN_INTERVAL_SECONDS` always claimed
was happening.

**This is a floor on spacing, not a quota.** It does not count tokens, does
not know a provider's limits, and cannot stop a sustained overrun. The real
constraint is the provider's own limit, and we learn where it is from the
429s the call log records. What this prevents is the narrow, avoidable case:
forty articles in a batch becoming forty simultaneous requests, which turns
a rate limit that would otherwise have been fine into a wall of retries.

**It blocks the calling thread.** Deliberate, and safe here because every
caller is either a worker job or a request that is already waiting on a
model, and nothing holds a database transaction open across it that was not
already held across the HTTP call it precedes.
"""

from __future__ import annotations

import threading
import time

#: A floor on the gap between consecutive calls to one provider from this
#: process. Enough to turn a simultaneous burst into a queue, small enough to
#: be invisible on any single call.
DEFAULT_MIN_INTERVAL_SECONDS = 0.5


class Pace:
    """Keeps consecutive calls through this gate a minimum distance apart."""

    def __init__(self, min_interval: float) -> None:
        self._min_interval = min_interval
        self._last = 0.0
        self._lock = threading.Lock()

    @property
    def min_interval(self) -> float:
        return self._min_interval

    def wait(self) -> None:
        """Block until this gate's minimum interval has elapsed.

        The sleep happens while the lock is held, on purpose: callers have to
        queue behind one another rather than all reading the same stale
        `_last` and all concluding they are clear to go.
        """
        if self._min_interval <= 0:
            return
        with self._lock:
            gap = time.monotonic() - self._last
            if gap < self._min_interval:
                time.sleep(self._min_interval - gap)
            self._last = time.monotonic()


_gates: dict[str, Pace] = {}
_registry_lock = threading.Lock()


def for_provider(name: str, min_interval: float = DEFAULT_MIN_INTERVAL_SECONDS) -> Pace:
    """The one gate for this provider in this process.

    `min_interval` applies when the gate is first created and is ignored
    afterwards. A later caller asking for a different interval would
    otherwise widen or narrow a gate that others are already queued on, and
    the spacing everyone got would depend on construction order.
    """
    with _registry_lock:
        gate = _gates.get(name)
        if gate is None:
            gate = Pace(min_interval)
            _gates[name] = gate
        return gate


def reset() -> None:
    """Forget every gate. For tests, which must not be made to wait on gates
    that earlier tests have already used."""
    with _registry_lock:
        _gates.clear()

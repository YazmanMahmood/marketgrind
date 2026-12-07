"""Collection: where articles come from, and what is read out of them.

One constant lives here rather than in the collector that writes it, because
the reading side needs it too. `python -m app.cli seed-demo` writes obviously
fake rows so the interface can be looked at before a collection run has
happened, and nothing that computes a figure a user acts on may read them.
"""

from __future__ import annotations

#: Demo rows live on the reserved .invalid top-level domain, which can never
#: resolve. That makes them impossible to confuse with anything collected.
DEMO_MARKER = "demo.marketgrind.invalid"

__all__ = ["DEMO_MARKER"]

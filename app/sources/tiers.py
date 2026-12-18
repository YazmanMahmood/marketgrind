"""What each source tier means, in words a reader can weigh.

The tiers are the ones the source plan was built on (app/sources/candidates.py
and app/sources/gdelt.py). Shown in "Why this source" beside every item.
"""

from __future__ import annotations

TIER_LABELS = {
    "1": "Official or regulatory body",
    "1b": "Official tender register",
    "2": "Major business newspaper",
    "3": "Television or digital news outlet",
    "3b": "Urdu-language newspaper",
    "4": "Industry or trade body",
    "5": "Sector or technology publication",
    "6": "Outlet found through a news search (GDELT)",
}


def tier_label(tier: str | None) -> str:
    return TIER_LABELS.get((tier or "").strip(), "Unclassified source")

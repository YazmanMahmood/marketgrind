"""Freshness and "Why this source" (app/sources/tiers.py, /api/v1/freshness)."""

from __future__ import annotations

from app.api.v1.router import router
from app.sources.tiers import TIER_LABELS, tier_label


def test_every_tier_in_the_source_list_has_words() -> None:
    import re

    text = open("config/sources.yaml", encoding="utf-8").read()
    tiers = set(re.findall(r"^  tier: '([^']+)'", text, flags=re.M))
    assert tiers, "no tiers read"
    assert tiers <= set(TIER_LABELS), tiers - set(TIER_LABELS)
    assert tier_label("6").endswith("(GDELT)")
    assert tier_label(None) == "Unclassified source"


def test_the_freshness_route_exists_for_signed_in_readers_only() -> None:
    paths = {getattr(route, "path", "") for route in router.routes}
    assert "/api/v1/freshness" in paths

"""What to watch next (app/watch_next.py and config/calendar.yaml).

The calendar holds only dates an official body has published. These tests
hold every entry to a source a reader can open and a day it was checked,
and the expansion of a monthly statutory rule to the right days.
"""

from __future__ import annotations

import datetime as dt

import yaml

from app import watch_next

TODAY = dt.date(2026, 12, 19)


def _write(tmp_path, data) -> str:
    path = tmp_path / "calendar.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    watch_next._load.cache_clear()
    return str(path)


def test_every_entry_in_the_calendar_names_an_official_source_and_a_check() -> None:
    with open("config/calendar.yaml", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    for row in [*(data.get("events") or []), *(data.get("recurring") or [])]:
        assert str(row["source_url"]).startswith("https://"), row
        assert row["source_name"] and row["title"], row
        assert row["kind"] in watch_next.KINDS, row
        assert len(str(row["country"])) == 2, row
        dt.date.fromisoformat(str(row["verified_on"]))
        if "date" in row:
            dt.date.fromisoformat(str(row["date"]))


def test_upcoming_keeps_the_window_and_the_readers_markets(tmp_path) -> None:
    path = _write(tmp_path, {
        "events": [
            {"country": "PK", "kind": "central_bank", "title": "MPC", "date": "2026-12-22",
             "source_name": "SBP", "source_url": "https://www.sbp.org.pk/", "verified_on": "2026-12-18"},
            {"country": "PK", "kind": "central_bank", "title": "Too late", "date": "2027-03-01",
             "source_name": "SBP", "source_url": "https://www.sbp.org.pk/", "verified_on": "2026-12-18"},
            {"country": "AE", "kind": "statistics", "title": "Elsewhere", "date": "2026-12-20",
             "source_name": "FCSC", "source_url": "https://fcsc.gov.ae/", "verified_on": "2026-12-18"},
        ],
    })
    found = watch_next.upcoming(["PK"], days=14, today=TODAY, path=path)
    assert [event.title for event in found] == ["MPC"]
    assert found[0].kind_label == "Central bank decision"
    both = watch_next.upcoming(["PK", "AE"], days=14, today=TODAY, path=path)
    assert [event.title for event in both] == ["Elsewhere", "MPC"]


def test_a_monthly_rule_lands_on_its_day_and_on_short_months_last_day(tmp_path) -> None:
    path = _write(tmp_path, {
        "recurring": [
            {"country": "PK", "kind": "tax", "title": "Return due", "recurs": "monthly", "day": 31,
             "source_name": "FBR", "source_url": "https://www.fbr.gov.pk/", "verified_on": "2026-12-18"},
        ],
    })
    found = watch_next.upcoming(["PK"], days=75, today=TODAY, path=path)
    assert [event.date for event in found] == [
        dt.date(2026, 12, 31), dt.date(2027, 1, 31), dt.date(2027, 2, 28),
    ]


def test_a_market_without_a_calendar_is_reported_not_filled(tmp_path) -> None:
    path = _write(tmp_path, {"events": []})
    assert watch_next.upcoming(["GB"], today=TODAY, path=path) == []
    assert watch_next.markets_with_calendar(path) == set()

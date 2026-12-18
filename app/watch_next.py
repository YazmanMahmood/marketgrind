"""What to watch next: scheduled events that move costs, from official calendars.

Nothing here is predicted. Every event is a date an official body has
published -- a central bank's meeting calendar, a statistics office's
release calendar, a statutory tax deadline -- held in `config/calendar.yaml`
with the URL it was read from and the day somebody checked it. A recurring
statutory deadline ("the 18th of every month") is held as a rule and
expanded here, and still names the rule's source.

Regulations with a future effective date (app/regulations.py) join the same
list through the route, so "next 14 days" is one answer.

A market with nothing in the file gets nothing, and the page says the
calendar for that market is not available yet rather than inventing one.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

CALENDAR_PATH = Path(__file__).resolve().parents[1] / "config" / "calendar.yaml"

#: The kinds an event may be, and how the page names them.
KINDS: dict[str, str] = {
    "central_bank": "Central bank decision",
    "inflation": "Inflation release",
    "fuel": "Fuel price review",
    "budget": "Budget",
    "tax": "Tax deadline",
    "regulation": "Regulation takes effect",
    "statistics": "Statistics release",
    "tender": "Tender closes",
}


@dataclass(frozen=True)
class ScheduledEvent:
    country: str
    kind: str
    title: str
    date: dt.date
    source_name: str
    source_url: str
    verified_on: dt.date
    note: str = ""

    @property
    def kind_label(self) -> str:
        return KINDS.get(self.kind, self.kind.replace("_", " ").capitalize())


@lru_cache(maxsize=4)
def _load(path: str) -> tuple[tuple[dict, ...], tuple[dict, ...]]:
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    except FileNotFoundError:
        return (), ()
    return tuple(data.get("events") or ()), tuple(data.get("recurring") or ())


def _as_date(value) -> dt.date:
    return value if isinstance(value, dt.date) else dt.date.fromisoformat(str(value))


def _expand(rule: dict, start: dt.date, end: dt.date) -> list[dt.date]:
    """The dates a monthly rule falls on between start and end, inclusive.

    `day` past the end of a month falls on the month's last day, which is
    how "the 31st" deadlines are written in practice. `starts`/`until`
    bound the rule to the period its source covers.
    """
    import calendar as stdlib_calendar

    if rule.get("recurs") != "monthly":
        return []
    first = max(start, _as_date(rule["starts"])) if rule.get("starts") else start
    last = min(end, _as_date(rule["until"])) if rule.get("until") else end
    out: list[dt.date] = []
    year, month = first.year, first.month
    while (year, month) <= (last.year, last.month):
        days_in = stdlib_calendar.monthrange(year, month)[1]
        when = dt.date(year, month, min(int(rule["day"]), days_in))
        if first <= when <= last:
            out.append(when)
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return out


def upcoming(
    countries,
    days: int = 14,
    today: dt.date | None = None,
    path: str | None = None,
) -> list[ScheduledEvent]:
    """Events in these markets from today for `days` days, soonest first."""
    today = today or dt.date.today()
    end = today + dt.timedelta(days=days)
    wanted = {code.upper() for code in countries}
    events, rules = _load(path or str(CALENDAR_PATH))

    out: list[ScheduledEvent] = []
    for row in events:
        if str(row["country"]).upper() not in wanted:
            continue
        when = _as_date(row["date"])
        if today <= when <= end:
            out.append(_event(row, when))
    for rule in rules:
        if str(rule["country"]).upper() not in wanted:
            continue
        for when in _expand(rule, today, end):
            out.append(_event(rule, when))
    return sorted(out, key=lambda event: (event.date, event.country, event.title))


def markets_with_calendar(path: str | None = None) -> set[str]:
    """Which markets the file holds anything for."""
    events, rules = _load(path or str(CALENDAR_PATH))
    return {str(row["country"]).upper() for row in (*events, *rules)}


def _event(row: dict, when: dt.date) -> ScheduledEvent:
    return ScheduledEvent(
        country=str(row["country"]).upper(),
        kind=str(row["kind"]),
        title=str(row["title"]),
        date=when,
        source_name=str(row["source_name"]),
        source_url=str(row["source_url"]),
        verified_on=_as_date(row["verified_on"]),
        note=str(row.get("note") or ""),
    )

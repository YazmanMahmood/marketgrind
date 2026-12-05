"""Jinja2 setup, and the filters every template relies on.

The filters exist so that no template ever formats a date or a number by
hand. Times in particular: everything in the database is stored in UTC, and
everything shown to a person is in Asia/Karachi, because the reader is in
Pakistan and a timestamp they have to convert in their head is a timestamp
they will misread.
"""

from __future__ import annotations

import datetime as dt
import hashlib
from pathlib import Path
from typing import Any

from fastapi.templating import Jinja2Templates

from app.config import get_settings
from app.design.tokens import (
    tone_for_direction,
    tone_for_sentiment,
    tone_for_urgency,
)

TEMPLATE_DIR = Path(__file__).resolve().parents[1] / "templates"
STATIC_DIR = Path(__file__).resolve().parents[1] / "static"

templates = Jinja2Templates(directory=str(TEMPLATE_DIR))


def _asset_version() -> str:
    """A short hash of the stylesheet, appended to its URL.

    The file is served with a long cache lifetime, so without this a reader
    who has the old stylesheet keeps it after a deploy. Computed once at
    import: the file cannot change while the process is running.
    """
    css = STATIC_DIR / "css" / "marketgrind.css"
    try:
        return hashlib.sha256(css.read_bytes()).hexdigest()[:10]
    except OSError:
        # Missing stylesheet is a packaging problem, not a reason to refuse
        # to render. The page will be unstyled and obviously wrong.
        return "dev"


ASSET_VERSION = _asset_version()


def _aware(value: dt.datetime) -> dt.datetime:
    """Treat a naive datetime as UTC.

    Postgres gives back aware datetimes for timestamptz columns, but a value
    built in Python and not yet round-tripped may be naive, and formatting
    that as local time would silently shift it by five hours.
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=dt.UTC)
    return value


def karachi(value: dt.datetime | None, fmt: str = "%d %b %Y, %H:%M") -> str:
    """A UTC timestamp as Pakistan Standard Time."""
    if value is None:
        return "—"
    return _aware(value).astimezone(get_settings().tz).strftime(fmt)


def clock(value: dt.datetime | None) -> str:
    return karachi(value, "%H:%M")


def ago(value: dt.datetime | None) -> str:
    """How long ago, in words. The admin pages use this constantly: "4 min
    ago" answers "is this working" faster than a timestamp does."""
    if value is None:
        return "never"

    delta = dt.datetime.now(dt.UTC) - _aware(value)
    seconds = int(delta.total_seconds())

    if seconds < 0:
        return "just now"
    if seconds < 60:
        return f"{seconds}s ago"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} min ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours}h ago"
    days = hours // 24
    if days < 30:
        return f"{days}d ago"
    return karachi(value, "%d %b %Y")


def duration(milliseconds: int | float | None) -> str:
    if milliseconds is None:
        return "—"
    if milliseconds < 1000:
        return f"{int(milliseconds)} ms"
    return f"{milliseconds / 1000:.1f} s"


def num(value: Any) -> str:
    """Thousands separators, and an em dash for nothing at all."""
    if value is None:
        return "—"
    try:
        if isinstance(value, float) and not value.is_integer():
            return f"{value:,.2f}"
        return f"{int(value):,}"
    except (TypeError, ValueError):
        return str(value)


def pct(part: Any, whole: Any, places: int = 1) -> str:
    """A percentage, or an em dash when the denominator is zero.

    Dividing by zero in a template produces a 500 on an admin page at exactly
    the moment somebody is trying to find out why nothing is working.
    """
    try:
        part, whole = float(part or 0), float(whole or 0)
    except (TypeError, ValueError):
        return "—"
    if whole == 0:
        return "—"
    return f"{part / whole * 100:.{places}f}%"


def shorten(value: str | None, length: int = 90) -> str:
    if not value:
        return "—"
    value = " ".join(value.split())
    return value if len(value) <= length else value[: length - 1] + "…"


templates.env.filters.update(
    {
        "karachi": karachi,
        "clock": clock,
        "ago": ago,
        "duration": duration,
        "num": num,
        "shorten": shorten,
    }
)
templates.env.globals.update(
    {
        "pct": pct,
        "now": lambda: dt.datetime.now(get_settings().tz),
        "asset_version": ASSET_VERSION,
        # Tone lookups, so that no template decides for itself what colour a
        # price rise is. See app/design/tokens.py.
        "tone_for_urgency": tone_for_urgency,
        "tone_for_direction": tone_for_direction,
        "tone_for_sentiment": tone_for_sentiment,
    }
)

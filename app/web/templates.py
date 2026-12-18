"""Jinja2 setup, and the filters every template relies on.

The filters exist so that no template ever formats a date or a number by
hand. Times in particular: everything in the database is stored in UTC, and
everything shown to a person is in the market's own time, because a
timestamp a reader has to convert in their head is a timestamp they will
misread.

Which timezone that is comes from TIMEZONE, defaulting to Asia/Karachi. The
filter is called `local` rather than `karachi` for the same reason money is
written by `money` rather than `rupees`: a name that hard-codes one market
is how the assumption gets back in, and this one had already got in once.
"""

from __future__ import annotations

import datetime as dt
import hashlib
from pathlib import Path
from typing import Any

from fastapi.templating import Jinja2Templates

from app.config import get_settings
from app.countries import abbreviate_money
from app.design.tokens import (
    tone_for_confidence,
    tone_for_direction,
    tone_for_sentiment,
    tone_for_urgency,
)

TEMPLATE_DIR = Path(__file__).resolve().parents[1] / "templates"
STATIC_DIR = Path(__file__).resolve().parents[1] / "static"

templates = Jinja2Templates(directory=str(TEMPLATE_DIR))


def _asset_version() -> str:
    """A short hash of the stylesheets and scripts, appended to their URLs.

    The files are served with a long cache lifetime, so without this a
    reader who has the old stylesheet keeps it after a deploy. One hash over
    all of them rather than one each: a deploy that changes any of them
    changes every URL, which costs one extra fetch and cannot leave a page
    with a new template and an old script. Computed once at import: the
    files cannot change while the process is running.
    """
    digest = hashlib.sha256()
    for name in ("css/marketgrind.css", "css/admin.css", "js/theme.js", "js/admin-theme.js"):
        try:
            digest.update((STATIC_DIR / name).read_bytes())
        except OSError:
            # A missing file is a packaging problem, not a reason to refuse
            # to render. The page will be unstyled and obviously wrong.
            digest.update(b"missing:" + name.encode())
    return digest.hexdigest()[:10]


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


def local(value: dt.datetime | None, fmt: str = "%d %b %Y, %H:%M") -> str:
    """A UTC timestamp in the market's own time.

    `local`, not `karachi`. The function always read TIMEZONE and always
    honoured it -- the name was the bug. A deployment set to Asia/Dubai had
    templates full of `| karachi` rendering Gulf Standard Time, and somebody
    checking why a timestamp looked wrong would have gone looking for a
    Karachi conversion that does not exist.
    """
    if value is None:
        return "—"
    return _aware(value).astimezone(get_settings().tz).strftime(fmt)


def clock(value: dt.datetime | None) -> str:
    return local(value, "%H:%M")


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
    return local(value, "%d %b %Y")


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


def _explain_match(match) -> str:
    """Imported lazily: app.users.feed imports the model layer, and the
    template environment is built before that is wanted."""
    from app.users.feed import explain_match

    return explain_match(match)


def sparkline(points, width: int = 240, height: int = 48) -> str:
    """A price series as an SVG path, computed in Python.

    No charting library, and no data copied into JavaScript. The reader is on
    a phone on a Pakistani mobile connection; a 300 KB chart bundle to draw
    forty points is the wrong trade, and the same argument that keeps the rest
    of this stylesheet hand-written applies here.

    Returns the `d` attribute of a path, scaled into the box. An empty string
    when there are fewer than two points, because one point is a dot and
    drawing it as a flat line would assert a stability the data does not show.
    """
    values = [float(value) for _, value in points]
    if len(values) < 2:
        return ""

    low, high = min(values), max(values)
    span = high - low
    step = width / (len(values) - 1)
    # A perfectly flat series would divide by zero; it is drawn down the
    # middle, which is what it is.
    def y_for(value: float) -> float:
        if span == 0:
            return height / 2
        return height - ((value - low) / span) * height

    parts = [f"M 0 {y_for(values[0]):.1f}"]
    for index, value in enumerate(values[1:], start=1):
        parts.append(f"L {index * step:.1f} {y_for(value):.1f}")
    return " ".join(parts)


def money(value: Any, currency: str | None = None) -> str:
    """An amount, written the way its own market writes it.

    The currency comes from the row being rendered -- a business profile, or
    an impact estimate stored with the currency it was computed in. Omitting
    it falls back to Pakistan, which is correct for every row in the database
    today and would have stayed correct right up until it silently was not.

    The formatting itself lives in `app.countries` beside the market table,
    because the frontend needs the identical rules and a filter module is not
    somewhere a second implementation can read from.
    """
    if value is None:
        return "—"
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return "—"
    return abbreviate_money(amount, currency)


def percent_of_cost(value: Any, places: int = 1) -> str:
    """A stored fraction as a percentage: 0.0123 -> '1.2%'.

    The impact columns hold fractions rather than 0-100 numbers, so that the
    arithmetic in app/impact/ never has to divide by a hundred. This is the
    one place that conversion happens on the way out.
    """
    if value is None:
        return "—"
    try:
        scaled = abs(float(value)) * 100
    except (TypeError, ValueError):
        return "—"
    if scaled == 0:
        return "0%"
    # The number of places follows the size. A fuel revision often lands at
    # a tenth of a per cent of total costs, and "0.1% to 0.1%" is not a range.
    if scaled >= 10:
        return f"{scaled:.0f}%"
    if scaled >= 1:
        return f"{scaled:.{places}f}%"
    if scaled >= 0.01:
        return f"{scaled:.2f}%"
    return "under 0.01%"


def shorten(value: str | None, length: int = 90) -> str:
    if not value:
        return "—"
    value = " ".join(value.split())
    return value if len(value) <= length else value[: length - 1] + "…"


templates.env.filters.update(
    {
        "local": local,
        "clock": clock,
        "ago": ago,
        "duration": duration,
        "num": num,
        "money": money,
        "cost_share": percent_of_cost,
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
        "tone_for_confidence": tone_for_confidence,
        # Why an alert reached this reader. A global rather than a filter so
        # that every page wording it uses the same sentence.
        "explain_match": _explain_match,
        "sparkline": sparkline,
    }
)

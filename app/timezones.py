"""Whose clock a time is read on.

Until Stage 1 of the international work the product had one timezone, the
deployment's (`TIMEZONE`, Asia/Karachi), and every reader's "8 am" meant 8
am in Karachi. That was right while every reader was in Pakistan and wrong
by three to five hours for a Gulf business, and the United States and
Australia each span several zones, so a country's default is not enough
either. A business now carries its own zone (`business_profiles.timezone`),
set from its city at onboarding and changeable in settings; this module is
the one place that turns a user into a clock.

The deployment timezone keeps two jobs: the admin portal, which is read by
the operator, and anything rendered for nobody in particular.
"""

from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app import countries
from app.config import get_settings


def zone_name_for(profile) -> str:
    """The IANA name of this business's zone: its own, else its country's."""
    chosen = (getattr(profile, "timezone", None) or "").strip() if profile is not None else ""
    if chosen and is_real(chosen):
        return chosen
    country = getattr(profile, "country", None) if profile is not None else None
    return countries.by_code(country).timezone


def zone_for(user) -> ZoneInfo:
    """The clock a message to this reader is written on.

    A user without a profile has not finished onboarding; the deployment's
    zone stands in, which is what every message was written on before.
    """
    profile = getattr(user, "profile", None)
    if profile is None and getattr(user, "business_owner", None) is not None:
        # A team member keeps the hours of the business they read.
        profile = getattr(user.business_owner, "profile", None)
    if profile is None:
        return get_settings().tz
    return ZoneInfo(zone_name_for(profile))


def now_for(user, now: dt.datetime | None = None) -> dt.datetime:
    """This moment, on this reader's clock."""
    return (now or dt.datetime.now(dt.UTC)).astimezone(zone_for(user))


def label_for(zone: ZoneInfo | str, at: dt.datetime | None = None) -> str:
    """How a footer names the zone: "Asia/Karachi (PKT)".

    The IANA name is unambiguous and the abbreviation is what people read;
    together they say which clock without a table of friendly names that
    would need a line per zone.
    """
    tz = ZoneInfo(zone) if isinstance(zone, str) else zone
    moment = (at or dt.datetime.now(dt.UTC)).astimezone(tz)
    short = moment.tzname() or ""
    name = getattr(tz, "key", None) or str(tz)
    return f"{name} ({short})" if short and short != name else name


def choices_for(country_code: str | None) -> tuple[str, ...]:
    """The zones a business in this market may pick from, default first."""
    return countries.by_code(country_code).all_timezones


def is_real(name: str | None) -> bool:
    if not name:
        return False
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        return False
    return True

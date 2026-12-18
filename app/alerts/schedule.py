"""When a reader's messages go: daily or weekly digests, sections, quiet hours.

All on the business's own clock (app/timezones.py), including for a team
member, who reads the owner's business and so keeps its hours.

  frequency      "daily" at the chosen hour, or "weekly" on the chosen
                 weekday at that hour. A weekly digest looks back seven
                 days instead of three.
  sections       which kinds of item the digest carries. Null means all.
                 Urgent items are always carried, whatever is unticked:
                 a reader who turned off "Local news" still needs to hear
                 that the road to their warehouse is closed.
  quiet hours    a start and an end hour. Inside them no urgent email,
                 Telegram message or browser notification is sent; the
                 urgent alert is held, and goes when quiet hours end if it
                 is still under twelve hours old, or else in the next
                 digest. A window may cross midnight (22 to 7).
"""

from __future__ import annotations

import datetime as dt

from app.models.enums import MatchReason

FREQUENCIES = ("daily", "weekly")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
DAILY_WINDOW = dt.timedelta(days=3)
WEEKLY_WINDOW = dt.timedelta(days=7)

#: Sections a reader can choose, and the match reasons each covers.
SECTIONS: dict[str, tuple[str, frozenset]] = {
    "companies": ("Companies you watch", frozenset({MatchReason.COMPANY})),
    "costs": ("What you buy and your sector", frozenset({MatchReason.DEPENDENCY, MatchReason.INDUSTRY})),
    "local": ("Where you operate", frozenset({MatchReason.CITY})),
    "followed": ("Topics and terms you follow", frozenset({MatchReason.TOPIC, MatchReason.KEYWORD})),
}


def _business(user):
    return getattr(user, "business_owner", None) or user


def local_now(user, now: dt.datetime | None = None) -> dt.datetime:
    from app.timezones import now_for

    return now_for(_business(user), now)


def digest_due(user, now: dt.datetime | None = None) -> bool:
    """Whether this reader's digest goes in this hour, on the business's clock."""
    moment = local_now(user, now)
    if moment.hour != user.digest_hour:
        return False
    if (getattr(user, "digest_frequency", None) or "daily") == "weekly":
        return moment.weekday() == (getattr(user, "digest_weekday", None) or 0)
    return True


def window(user) -> dt.timedelta:
    weekly = (getattr(user, "digest_frequency", None) or "daily") == "weekly"
    return WEEKLY_WINDOW if weekly else DAILY_WINDOW


def section_of(match) -> str:
    reason = match.reason if isinstance(match.reason, MatchReason) else MatchReason(match.reason)
    for key, (_label, reasons) in SECTIONS.items():
        if reason in reasons:
            return key
    return "followed"


def keep(user, match, article) -> bool:
    """Whether the digest carries this item for this reader."""
    chosen = getattr(user, "digest_sections", None)
    if not chosen:
        return True
    from app.alerts.send import worth_an_immediate

    return section_of(match) in set(chosen) or worth_an_immediate(article)


def wants_findings(user) -> bool:
    chosen = getattr(user, "digest_sections", None)
    return not chosen or "companies" in set(chosen)


def in_quiet_hours(user, now: dt.datetime | None = None) -> bool:
    start, end = getattr(user, "quiet_start", None), getattr(user, "quiet_end", None)
    if start is None or end is None or start == end:
        return False
    hour = local_now(user, now).hour
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end

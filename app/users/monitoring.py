"""What the product watches for one reader, rule by rule, and how much
each rule has been firing.

The matcher (app/alerts/matching.py) decides what reaches a reader by six
rules, tried in order: a company they track, something they buy, a city
they are in, their own sector, a term they asked us to watch, a topic they
follow. The settings page lets them change most of those inputs, one card
each, but nowhere showed the rules *as rules* -- what each one is watching
right now, and which of them is making the noise. That is this page.

Two things it adds that nothing else had:

  the keywords   `business_profiles.monitoring_keywords` was written at
                 sign-up and by the profiler, and never editable after.
                 A term a reader asked us to watch on day one was theirs
                 for life. `save_keywords` is the first write to it from
                 a form.

  the counts     every match carries its reason and the exact value that
                 matched, so "you track Lucky Cement" fired 14 times this
                 month and "you follow tax" once is a question the rows
                 already answer. A reader who gets too much can see which
                 rule to loosen; one who gets nothing can see which rule
                 has nothing to watch.

What each rule is watching is read through the matcher's own
`load_interests`, so the terms shown are the terms compared -- including
the industry table's defaults that a reader never typed, which are shown
as such rather than hidden.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.alerts.matching import load_interests
from app.business.industries import _split
from app.models.enums import MatchReason
from app.models.matching import Match
from app.models.user import BusinessProfile, User

WINDOW_CHOICES = (30, 90, 180, 365)
DEFAULT_WINDOW = 30

#: The rules in the order the matcher tries them. The first that fits an
#: article is the reason stored, so order is part of what a reader sees.
RULE_ORDER = (
    MatchReason.COMPANY,
    MatchReason.DEPENDENCY,
    MatchReason.CITY,
    MatchReason.INDUSTRY,
    MatchReason.KEYWORD,
    MatchReason.TOPIC,
)

#: Where each rule's inputs are changed. `None` means on this page.
EDIT_AT: dict[MatchReason, str | None] = {
    MatchReason.COMPANY: "/competitors",
    MatchReason.DEPENDENCY: "/settings",
    MatchReason.CITY: "/settings",
    MatchReason.INDUSTRY: "/settings",
    MatchReason.KEYWORD: None,
    MatchReason.TOPIC: "/settings",
}

MAX_KEYWORDS = 40
MAX_KEYWORDS_TEXT = 1000


@dataclass
class Hit:
    value: str
    count: int


@dataclass
class Rule:
    reason: str
    #: What the rule is watching, in the words the reader will see in a
    #: match explanation.
    terms: list[str] = field(default_factory=list)
    #: Terms that come from the industry table rather than the reader --
    #: the dependency rule only. Shown so a builder learns why cement
    #: reaches them without having typed it.
    default_terms: list[str] = field(default_factory=list)
    matched: int = 0
    top: list[Hit] = field(default_factory=list)
    edit_at: str | None = None


@dataclass
class Monitoring:
    rules: list[Rule]
    total: int
    window_days: int
    keywords_text: str
    industry_label: str


def window_for(days: int | None) -> int:
    return days if days in WINDOW_CHOICES else DEFAULT_WINDOW


def _counts(
    db: Session, user: User, since: dt.datetime
) -> tuple[dict[MatchReason, int], dict[MatchReason, list[Hit]]]:
    """Matches per reason, and the values that fired most, in one query."""
    rows = db.execute(
        select(Match.reason, Match.matched_value, func.count(Match.id))
        .where(Match.user_id == user.id, Match.matched_at >= since)
        .group_by(Match.reason, Match.matched_value)
    ).all()

    totals: dict[MatchReason, int] = defaultdict(int)
    hits: dict[MatchReason, list[Hit]] = defaultdict(list)
    for reason, value, count in rows:
        totals[reason] += int(count)
        hits[reason].append(Hit(value=value, count=int(count)))
    for reason in hits:
        hits[reason].sort(key=lambda hit: (-hit.count, hit.value.lower()))
        hits[reason] = hits[reason][:5]
    return totals, hits


def build(db: Session, user: User, days: int = DEFAULT_WINDOW) -> Monitoring:
    interests = load_interests(db, user)
    deps = interests.dependencies
    since = dt.datetime.now(dt.UTC) - dt.timedelta(days=days)
    totals, hits = _counts(db, user, since)

    own = set(deps.keywords) if deps is not None else set()
    industry_defaults = set(deps.industry.commodities) if deps is not None else set()
    bought = set(deps.commodities) if deps is not None else set()

    terms_for: dict[MatchReason, list[str]] = {
        # The names the reader typed, not the normalised forms; that is what
        # a match explanation shows too.
        MatchReason.COMPANY: sorted(set(interests.companies.values()), key=str.lower),
        MatchReason.DEPENDENCY: sorted(bought - industry_defaults),
        MatchReason.CITY: sorted(city.title() for city in interests.cities),
        MatchReason.INDUSTRY: [deps.industry.label] if deps is not None else [],
        MatchReason.KEYWORD: sorted(own),
        MatchReason.TOPIC: sorted(topic.replace("_", " ") for topic in interests.topics),
    }

    rules = [
        Rule(
            reason=reason.value,
            terms=terms_for[reason],
            default_terms=sorted(industry_defaults) if reason is MatchReason.DEPENDENCY else [],
            matched=totals.get(reason, 0),
            top=hits.get(reason, []),
            edit_at=EDIT_AT[reason],
        )
        for reason in RULE_ORDER
    ]

    profile = user.profile
    return Monitoring(
        rules=rules,
        total=sum(totals.values()),
        window_days=days,
        keywords_text=(profile.monitoring_keywords if profile else None) or "",
        industry_label=deps.industry.label if deps is not None else "",
    )


def normalise_keywords(text: str | None) -> list[str]:
    """The terms a box of text asks us to watch, cleaned the way the
    matcher will read them, duplicates and the unmatchable dropped.

    Under three characters never matches (the matcher refuses it), so it
    is dropped here rather than stored as a promise that cannot be kept.
    """
    seen: list[str] = []
    for term in _split(text):
        if len(term) < 3 or term in seen:
            continue
        seen.append(term)
    return seen[:MAX_KEYWORDS]


def save_keywords(db: Session, user: User, text: str | None) -> list[str]:
    """Replace the watched terms with these. Returns what was kept.

    Stored as the comma-joined clean list, so what the reader sees next
    time is exactly what is being matched, not what they typed.
    """
    terms = normalise_keywords(text)
    profile = user.profile
    if profile is None:
        profile = BusinessProfile(user_id=user.id, industry="other")
        db.add(profile)
        user.profile = profile
    profile.monitoring_keywords = (", ".join(terms)[:MAX_KEYWORDS_TEXT]) or None
    db.commit()
    return terms

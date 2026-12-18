"""The digest as something a reader can open on the site.

The Alerts page is the delivery log: each email, when, whether it went. This
is the newsletter itself -- the next issue as it stands right now, and any
past issue read again in the form it was sent in. Two things it does that
nothing else did:

  next issue    composed by the same function the scheduler calls
                (`send.compose_digest`), rendered by the same templates, so
                what is on screen is what will go at the chosen hour and not
                an approximation of it. It claims nothing: reading the
                preview does not stop the email.

  past issue    the sent HTML is not stored, and storing it would be a copy
                of every article's summary per reader per day. An issue is
                rebuilt from its `notification_items` instead, dated the day
                it went. That is a rebuild and the result says so: the
                articles read as they do today (an admin may have corrected
                a headline since), a match row that was pruned loses its
                "sent because" line, and the competitor section is not kept
                at all -- findings carry no sent record (see `recent_findings`).

The schedule block answers the question a reader actually has, "when is the
next one?", in the product's own timezone, because the hour they chose was
in that timezone.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.alerts import send as send_module
from app.alerts.render import render_digest
from app.config import get_settings
from app.models.content import Article
from app.models.enums import NotificationKind, Urgency
from app.models.matching import Match, Notification, NotificationItem
from app.models.user import User

#: Where a link inside an embedded issue opens. The page shows the HTML in a
#: frame; without this a click would load the whole app inside the frame.
LINK_TARGET = "_top"

#: The kinds that are newsletters rather than one-article alerts.
ISSUE_KINDS = (NotificationKind.DIGEST, NotificationKind.WEEKLY)

#: What a rebuilt issue is missing, in words the page repeats verbatim.
REBUILT_NOTE = (
    "Rebuilt from the record of what this issue carried, as those articles "
    "read today. The 'what your competitors said' section is not kept."
)


@dataclass
class Schedule:
    enabled: bool
    hour: int
    #: The next moment a digest can go, on the reader's own clock; None when
    #: nothing will be sent.
    next_at: dt.datetime | None
    suppressed: bool
    suppressed_reason: str | None
    #: The IANA zone the hour is read in, and how the page names it.
    timezone: str = ""
    timezone_label: str = ""


@dataclass
class NextIssue:
    subject: str
    item_count: int
    urgent_count: int
    finding_count: int
    html: str
    #: How far back the sender reaches, so the empty state can say "in the
    #: last three days" rather than "recently".
    window_days: int


@dataclass
class Issue:
    id: int
    subject: str | None
    status: str
    sent_at: dt.datetime | None
    item_count: int


@dataclass
class RebuiltIssue:
    issue: Issue
    html: str
    note: str = REBUILT_NOTE
    #: Articles the record names that no longer exist, so the page can say
    #: the issue is shorter than it was rather than show a wrong count.
    missing: int = 0


@dataclass
class Newsletters:
    schedule: Schedule
    next: NextIssue | None
    issues: list[Issue] = field(default_factory=list)
    total: int = 0


# -- the schedule ------------------------------------------------------------


def next_send_at(user: User, now: dt.datetime | None = None) -> dt.datetime | None:
    """When this reader's next digest can go.

    Today at their hour if that is still ahead, otherwise tomorrow. Compared
    in the product's timezone, exactly as `users_due_for_digest` does, so
    "08:00" here means the same clock as the sender's. None when the digest
    is off or the address is suppressed: a time for something that will not
    happen is worse than no time.
    """
    if not user.digest_enabled or user.email_suppressed_at is not None:
        return None
    from app.timezones import zone_for

    local = (now or dt.datetime.now(dt.UTC)).astimezone(zone_for(user))
    candidate = local.replace(hour=user.digest_hour, minute=0, second=0, microsecond=0)
    if candidate <= local:
        candidate += dt.timedelta(days=1)
    return candidate


def schedule_for(user: User, now: dt.datetime | None = None) -> Schedule:
    from app.timezones import label_for, zone_for

    zone = zone_for(user)
    return Schedule(
        timezone=getattr(zone, "key", str(zone)),
        timezone_label=label_for(zone, now),
        enabled=bool(user.digest_enabled),
        hour=user.digest_hour,
        next_at=next_send_at(user, now),
        suppressed=user.email_suppressed_at is not None,
        suppressed_reason=user.email_suppressed_reason,
    )


# -- the next issue ----------------------------------------------------------


def next_issue(db: Session, user: User) -> NextIssue | None:
    """The digest as it would go now, or None when it would not go at all.

    `compose_digest` is the sender's own decision; this only renders it. The
    sender skips a reader with nothing to say, and so does this.
    """
    pairs, findings = send_module.compose_digest(db, user)
    if not pairs and not findings:
        return None

    subject, html, _text, _unsubscribe = render_digest(
        user, pairs, findings, link_target=LINK_TARGET
    )
    urgent = sum(1 for _, article in pairs if article.effective_urgency == Urgency.HIGH)
    return NextIssue(
        subject=subject,
        item_count=len(pairs),
        urgent_count=urgent,
        finding_count=len(findings),
        html=html,
        window_days=send_module.DIGEST_WINDOW.days,
    )


# -- past issues -------------------------------------------------------------


def _issue(row: Notification) -> Issue:
    return Issue(
        id=row.id,
        subject=row.subject,
        status=row.status.value,
        sent_at=row.sent_at,
        item_count=row.item_count,
    )


def issues(db: Session, user: User, limit: int = 30) -> tuple[list[Issue], int]:
    """Past newsletters, newest first. Immediate alerts are not newsletters
    and are listed on the Alerts page instead."""
    where = (Notification.user_id == user.id, Notification.kind.in_(ISSUE_KINDS))
    rows = db.scalars(
        select(Notification)
        .where(*where)
        .order_by(Notification.created_at.desc())
        .limit(limit)
    )
    total = db.scalar(select(func.count(Notification.id)).where(*where)) or 0
    return [_issue(row) for row in rows], int(total)


def rebuild(db: Session, user: User, notification_id: int) -> RebuiltIssue | None:
    """Read a past issue again.

    Filtered on the reader's id as well as the issue's, so an id from
    somebody else's inbox answers "not found" and nothing more. Articles are
    put back in the order the sender used (newest first), and each is paired
    with its match row where one survives -- an outer join, because
    `prune-matches` may have removed it and that must not remove the article
    from the issue.
    """
    row = db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.user_id == user.id,
            Notification.kind.in_(ISSUE_KINDS),
        )
    )
    if row is None:
        return None

    named = db.execute(
        select(NotificationItem.article_id, Article, Match)
        .outerjoin(Article, Article.id == NotificationItem.article_id)
        .outerjoin(
            Match,
            (Match.user_id == NotificationItem.user_id)
            & (Match.article_id == NotificationItem.article_id),
        )
        .where(NotificationItem.notification_id == row.id)
    ).all()

    pairs = [(match, article) for _, article, match in named if article is not None]
    pairs.sort(
        key=lambda pair: pair[1].published_at or dt.datetime.min.replace(tzinfo=dt.UTC),
        reverse=True,
    )
    missing = sum(1 for _, article, _ in named if article is None)

    when = row.sent_at or row.created_at
    if pairs:
        _subject, html, _text, _unsubscribe = render_digest(
            user, pairs, [], when=when, link_target=LINK_TARGET
        )
    else:
        # Every article it carried is gone. There is no issue left to show;
        # say so in the same frame rather than render an empty greeting.
        html = ""
    return RebuiltIssue(issue=_issue(row), html=html, missing=missing)


# -- the page ----------------------------------------------------------------


def build(db: Session, user: User, limit: int = 30) -> Newsletters:
    listed, total = issues(db, user, limit=limit)
    return Newsletters(
        schedule=schedule_for(user),
        next=next_issue(db, user),
        issues=listed,
        total=total,
    )

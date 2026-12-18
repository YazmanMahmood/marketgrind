"""Building and sending the two kinds of alert email.

**Immediate** -- one high-urgency article, sent as soon as it is matched. A
fuel price change takes effect at midnight; a reader who hears about it in
tomorrow morning's digest has been told too late to do anything.

**Digest** -- everything else, once a day at the hour the user chose.

The invariant underneath both: *never tell the same user about the same
article twice.* That is not a check in this file. It is a unique constraint on
`notification_items (user_id, article_id)`, and the insert below is allowed to
fail against it -- an article that was already sent simply drops out of the
message being built. A retried job, a scheduler that fires twice, or two
workers during a deploy all produce the same result, which is the point of
putting the rule in the database rather than here.

Sending order is also deliberate: the row is written **before** the provider
is called. If the process dies mid-send, the worst case is a message that was
delivered but recorded as queued, which a person can see and resolve. The
other order risks a message sent twice with no record of the first.

That trade only holds for a death *between* the claim and the provider's
answer. A failure the provider reports -- a timeout, a 5xx -- is not a
message that might have gone out; it is one that did not, and the articles in
it are given back in the same commit that records the failure, so the next run
tries them again. Without that a provider that was down for ten minutes would
have silently swallowed every article matched that morning.

And a provider that *cannot* send is not asked to. Both jobs check the
configuration before touching a single user, because the claim is written
first: a run that discovered the missing API key on the first send would
already have marked that user's articles as told.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.alerts.render import render_digest, render_immediate
from app.config import get_settings
from app.email import EmailError, EmailProvider, SendResult, get_provider
from app.logging import get_logger
from app.models.content import Article
from app.models.enums import (
    SourceMethod,
    DeliveryStatus,
    NotificationChannel,
    NotificationKind,
    PipelineStage,
    Urgency,
)
from app.models.matching import Match, Notification, NotificationItem
from app.models.monitoring import PipelineEvent
from app.models.user import User

log = get_logger("alerts")

#: At most this many articles in one digest. Beyond it the message stops being
#: something a person reads over breakfast. The rest keep their unsent state
#: and lead tomorrow's.
MAX_DIGEST_ITEMS = 12

#: How far back a digest reaches. A user whose digest failed for two days
#: should get the backlog; a month of it would be unreadable.
DIGEST_WINDOW = dt.timedelta(days=3)

#: An immediate alert for something from last week is not an alert. If a
#: high-urgency article is older than this by the time it is matched,
#: something was broken and the digest is the right place for it.
IMMEDIATE_MAX_AGE = dt.timedelta(hours=12)


@dataclass
class SendStats:
    considered: int = 0
    sent: int = 0
    failed: int = 0
    suppressed: int = 0
    skipped_nothing_to_say: int = 0
    items: int = 0
    errors: list[tuple[str, str]] = field(default_factory=list)

    def summary_line(self) -> str:
        return (
            f"{self.considered} users considered, {self.sent} sent "
            f"({self.items} articles), {self.failed} failed, "
            f"{self.suppressed} suppressed, "
            f"{self.skipped_nothing_to_say} had nothing to say"
        )


# -- picking what to send ----------------------------------------------------


def unsent_matches(
    db: Session,
    user_id: int,
    since: dt.datetime | None = None,
    limit: int = MAX_DIGEST_ITEMS,
) -> list[tuple[Match, Article]]:
    """Matches this user has not been emailed about, newest first.

    The join to Article is here rather than lazy-loaded because every one of
    these is about to be rendered, and a digest of twelve articles should not
    be twelve extra queries.
    """
    cutoff = since or (dt.datetime.now(dt.UTC) - DIGEST_WINDOW)
    rows = db.execute(
        select(Match, Article)
        .join(Article, Match.article_id == Article.id)
        .where(
            Match.user_id == user_id,
            Match.notified_at.is_(None),
            Match.matched_at >= cutoff,
        )
        .order_by(Article.published_at.desc().nullslast(), Match.matched_at.desc())
        .limit(limit)
    ).all()
    return [(match, article) for match, article in rows]


def already_sent(db: Session, user_id: int, article_id: int) -> bool:
    """Has this user already been emailed about this article?

    A single-table lookup on the unique index, which is why `user_id` is
    denormalised onto `notification_items`. This runs for every candidate
    article in every digest.
    """
    return (
        db.scalar(
            select(NotificationItem.id).where(
                NotificationItem.user_id == user_id,
                NotificationItem.article_id == article_id,
            )
        )
        is not None
    )


def users_due_for_digest(db: Session, now: dt.datetime | None = None) -> list[User]:
    """Users whose digest hour is the current hour, on their own clock.

    A user who asks for 8 am means 8 am where they are, and getting that
    wrong by five hours is the kind of bug nobody reports -- they just stop
    opening the email. The hour is compared in each business's own zone
    (`app.timezones`), so a Lahore reader and a Dubai reader who both chose
    8 are picked up on different passes of the hourly job. Filtered in
    Python rather than SQL because the zone is a per-row conversion and the
    candidate list is every enabled reader, which is small.
    """
    from app.timezones import now_for

    from app.alerts.schedule import digest_due

    moment = now or dt.datetime.now(dt.UTC)
    candidates = db.scalars(
        select(User).where(
            User.is_active.is_(True),
            User.digest_enabled.is_(True),
            User.email_suppressed_at.is_(None),
        )
    )
    # Daily or weekly, at the hour chosen, on the business's clock.
    return [user for user in candidates if digest_due(user, moment)]


# -- sending -----------------------------------------------------------------


def _deliver(
    db: Session,
    user: User,
    kind: NotificationKind,
    subject: str,
    html: str,
    text: str,
    pairs: list[tuple[Match, Article]],
    provider: EmailProvider,
    unsubscribe: str | None,
) -> SendResult:
    """Write the record, claim the articles, then send.

    The claim is what makes this safe to retry. Inserting the
    `notification_items` rows *before* the provider is called means a second
    run cannot pick the same articles up, because the unique constraint
    refuses them.
    """
    now = dt.datetime.now(dt.UTC)

    notification = Notification(
        user_id=user.id,
        channel=NotificationChannel.EMAIL,
        kind=kind,
        subject=subject,
        item_count=len(pairs),
        status=DeliveryStatus.QUEUED,
    )
    db.add(notification)
    db.flush()

    claimed: list[tuple[Match, Article]] = []
    for match, article in pairs:
        item = NotificationItem(
            notification_id=notification.id, article_id=article.id, user_id=user.id
        )
        db.add(item)
        try:
            # A savepoint, so that one article that was already sent does not
            # roll back the whole message.
            with db.begin_nested():
                db.flush()
        except IntegrityError:
            log.debug(
                "article already sent to this user, dropping it from the message",
                extra={"user_id": user.id, "article_id": article.id},
            )
            continue
        claimed.append((match, article))

    if not claimed:
        # Everything in this message had already gone out. Record the
        # suppression rather than sending an empty email.
        notification.status = DeliveryStatus.SUPPRESSED
        notification.item_count = 0
        notification.error = "every article in this message had already been sent"
        db.commit()
        return SendResult(ok=False, provider=provider.name, suppressed=True,
                          error="nothing left to send")

    notification.item_count = len(claimed)
    for match, _ in claimed:
        # Only the match's own reader's: a team member being emailed about
        # the owner's match must not stop the owner being emailed about it.
        if match.user_id == user.id:
            match.notified_at = now
    db.commit()

    from app.email import EmailError, EmailMessage

    try:
        result = provider.send(
            EmailMessage(
                to=user.email,
                to_name=user.full_name,
                subject=subject,
                html=html,
                text=text,
                unsubscribe_url=unsubscribe,
            )
        )
    except EmailError:
        # Not configured. The caller stops the whole run on this, so the
        # claim is given back here before it propagates.
        db.execute(
            delete(NotificationItem).where(NotificationItem.notification_id == notification.id)
        )
        for match, _ in claimed:
            match.notified_at = None
        notification.status = DeliveryStatus.FAILED
        notification.error = "email provider not configured"
        db.commit()
        raise
    except Exception as exc:  # noqa: BLE001 -- a provider bug must not strand a claim
        # The claim was committed before the send. A provider that raised
        # instead of answering left the notification QUEUED and the articles
        # marked as sent, which is the one state nothing ever revisits: the
        # worker's console provider did exactly that on a character the
        # Windows code page could not encode. Treated as the failure it is,
        # so the articles go back and the record says what happened.
        result = SendResult(
            ok=False, provider=provider.name, error=f"{type(exc).__name__}: {exc}"[:300]
        )

    if result.ok:
        notification.status = DeliveryStatus.SENT
        notification.sent_at = dt.datetime.now(dt.UTC)
    elif result.suppressed:
        # We chose not to send -- a reserved domain, an unsubscribed address.
        # The claim stands: the articles were offered and declined, and
        # offering them again tomorrow would be declined again.
        notification.status = DeliveryStatus.SUPPRESSED
    elif not result.retry:
        # Either the provider may already have sent it (a timeout) or it has
        # said no in a way it will say again (a bad address). The claim
        # stands: giving the articles back would mean a duplicate in the
        # first case and the same refusal every ten minutes in the second,
        # with a new failed row each time.
        notification.status = DeliveryStatus.FAILED
    else:
        # We tried and the provider could not deliver. The claim was written
        # before the send so a retry could not double up; left in place now
        # it would do the opposite, and these articles would never be sent to
        # anyone. Give them back in the same commit that records the failure.
        notification.status = DeliveryStatus.FAILED
        db.execute(
            delete(NotificationItem).where(NotificationItem.notification_id == notification.id)
        )
        for match, _ in claimed:
            match.notified_at = None

    notification.provider_message_id = result.message_id
    notification.error = result.error
    db.commit()

    return result


def recent_findings(db: Session, user_id: int, hours: int = 24) -> list:
    """What this reader's watched companies said about themselves lately.

    Findings are read from the companies' own posts (see app/social), so
    they carry no match row and no "sent" record; the window is the digest
    interval, which is what stops yesterday's finding arriving twice. Loaded
    with their post and account, because the template links the post and
    names the platform.
    """
    from sqlalchemy.orm import joinedload

    from app.models.social import SocialFinding, SocialPost
    from app.models.user import TrackedCompany

    since = dt.datetime.now(dt.UTC) - dt.timedelta(hours=hours)
    return list(
        db.scalars(
            select(SocialFinding)
            .join(TrackedCompany, TrackedCompany.id == SocialFinding.tracked_company_id)
            .where(TrackedCompany.user_id == user_id, SocialFinding.created_at >= since)
            .options(
                joinedload(SocialFinding.company),
                joinedload(SocialFinding.post).joinedload(SocialPost.profile),
            )
            .order_by(SocialFinding.created_at.desc())
            .limit(20)
        )
    )


def compose_digest(
    db: Session, user: User
) -> tuple[list[tuple[Match, Article]], list]:
    """What this reader's digest would carry if it went now.

    The one place that decision is made. The scheduler sends exactly this,
    and the Newsletters page shows exactly this as the next issue -- so the
    preview cannot promise an article the send then drops, or the other way
    round. Nothing here claims an article; that happens at send time.
    """
    from app.alerts import schedule

    business_id = getattr(user, "business_owner_id", None) or user.id
    since = dt.datetime.now(dt.UTC) - schedule.window(user)
    if business_id == user.id:
        pairs = unsent_matches(db, user.id, since=since)
    else:
        # A team member reads the owner's matches. Whether the owner has
        # been emailed about one is not this person's business, so the
        # owner's `notified_at` is ignored and only this person's own sent
        # items are excluded.
        pairs = member_matches(db, business_id, since=since)
    pairs = [(m, a) for m, a in pairs if not already_sent(db, user.id, a.id)]
    # The sections the reader chose; urgent items always stay.
    pairs = [(m, a) for m, a in pairs if schedule.keep(user, m, a)]
    hours = int(schedule.window(user).total_seconds() // 3600) if schedule.window(user) > schedule.DAILY_WINDOW else 24
    findings = recent_findings(db, business_id, hours=hours) if schedule.wants_findings(user) else []
    return pairs, findings


def member_matches(
    db: Session, owner_id: int, limit: int = MAX_DIGEST_ITEMS, since: dt.datetime | None = None
) -> list[tuple[Match, Article]]:
    """The owner's recent matches, for a team member's digest."""
    cutoff = since or (dt.datetime.now(dt.UTC) - DIGEST_WINDOW)
    rows = db.execute(
        select(Match, Article)
        .join(Article, Match.article_id == Article.id)
        .where(Match.user_id == owner_id, Match.matched_at >= cutoff)
        .order_by(Article.published_at.desc().nullslast(), Match.matched_at.desc())
        .limit(limit)
    ).all()
    return [(match, article) for match, article in rows]


def send_digest_to(
    db: Session,
    user: User,
    provider: EmailProvider,
    stats: SendStats,
) -> None:
    """Build and send one user's digest. Never raises for an ordinary failure."""
    pairs, findings = compose_digest(db, user)

    if not pairs and not findings:
        stats.skipped_nothing_to_say += 1
        return

    subject, html, text, unsubscribe = render_digest(user, pairs, findings)
    result = _deliver(
        db, user, NotificationKind.DIGEST, subject, html, text, pairs, provider, unsubscribe
    )
    _record(result, stats, user, len(pairs))


def send_immediate_to(
    db: Session,
    user: User,
    match: Match,
    article: Article,
    provider: EmailProvider,
    stats: SendStats,
) -> None:
    subject, html, text, unsubscribe = render_immediate(user, match, article)
    result = _deliver(
        db,
        user,
        NotificationKind.IMMEDIATE,
        subject,
        html,
        text,
        [(match, article)],
        provider,
        unsubscribe,
    )
    _record(result, stats, user, 1)
    if result.ok:
        # The same alert on Telegram, for a reader who connected it. Only
        # after the email went: a refused or duplicate send stays refused.
        from app.alerts import telegram

        telegram.send_to(db, user, subject, text)
        from app.alerts import webpush

        webpush.send_to(db, user, subject, article.display_title, f"/feed/{article.id}")


def _record(result: SendResult, stats: SendStats, user: User, items: int) -> None:
    if result.ok:
        stats.sent += 1
        stats.items += items
    elif result.suppressed:
        stats.suppressed += 1
    else:
        stats.failed += 1
        stats.errors.append((user.email, result.error or "unknown"))
        log.warning(
            "email failed",
            extra={"user_id": user.id, "detail": (result.error or "")[:200]},
        )


# -- the jobs ----------------------------------------------------------------


def _require_configured(provider: EmailProvider) -> None:
    """Refuse to start a run on a provider that cannot send.

    `_HttpProvider.send` raises EmailError when the key or the sender is
    missing -- but by then `_deliver` has already claimed the user's articles
    and committed. On a deployment with EMAIL_PROVIDER set and EMAIL_API_KEY
    forgotten, that burned every match on every run: notified, never sent,
    and never retried because the claim rows said they had gone. Asking first
    costs nothing and means a misconfigured provider stops the run before it
    has touched anyone.
    """
    check = provider.verify()
    if not check.ok:
        raise EmailError(check.error or f"the {provider.name} provider is not configured")


def run_digests(db: Session, provider: EmailProvider | None = None) -> SendStats:
    """Send the digest to every user whose chosen hour it is."""
    stats = SendStats()
    provider = provider or get_provider()
    _require_configured(provider)

    users = users_due_for_digest(db)
    stats.considered = len(users)
    if not users:
        return stats

    log.info("digest run starting", extra={"users": len(users), "provider": provider.name})

    for user in users:
        # Captured first: after a rollback the row is expired, and reading
        # it inside the except would run a query on the connection that
        # just failed.
        who_id, who_email = user.id, user.email
        try:
            send_digest_to(db, user, provider, stats)
        except EmailError:
            # Configuration is wrong. It will be wrong for every other user
            # too, so stop rather than failing fifty sends in a row.
            db.rollback()
            raise
        except Exception as exc:
            db.rollback()
            stats.failed += 1
            stats.errors.append((who_email, f"{type(exc).__name__}: {exc}"[:200]))
            log.error(
                "digest failed for one user",
                extra={"user_id": who_id, "detail": f"{type(exc).__name__}: {exc}"[:300]},
            )

    _record_event(db, stats, "digest")
    log.info("digest run finished", extra={"result": stats.summary_line()})
    return stats


def worth_an_immediate(article: Article) -> bool:
    """High urgency, relevant, and from somewhere we can vouch for.

    An article whose only source is a GDELT search row came from a domain
    nobody here configured -- a search index found it, and nothing else
    speaks for it. It reaches the feed and the digest, labelled; it does
    not interrupt a reader's morning on its own. The same story from a
    configured publisher is filed under that publisher and qualifies.
    """
    if article.effective_urgency != Urgency.HIGH or not article.effective_relevant:
        return False
    source = getattr(article, "source", None)
    if source is not None and source.method == SourceMethod.GDELT:
        return False
    return True


def run_immediate_alerts(db: Session, provider: EmailProvider | None = None) -> SendStats:
    """Email every high-urgency match that has not gone out yet."""
    stats = SendStats()
    provider = provider or get_provider()
    _require_configured(provider)
    cutoff = dt.datetime.now(dt.UTC) - IMMEDIATE_MAX_AGE

    rows = db.execute(
        select(Match, Article, User)
        .join(Article, Match.article_id == Article.id)
        .join(User, Match.user_id == User.id)
        .where(
            Match.notified_at.is_(None),
            Match.matched_at >= cutoff,
            User.is_active.is_(True),
            User.immediate_alerts_enabled.is_(True),
            User.email_suppressed_at.is_(None),
        )
        .order_by(Match.matched_at)
    ).all()

    # Team members get the owner's urgent matches on their own switches.
    # Their own sent items, not the owner's `notified_at`, say whether they
    # have had one: `_deliver` refuses an article already sent to them.
    Member = aliased(User)
    member_rows = db.execute(
        select(Match, Article, Member)
        .join(Article, Match.article_id == Article.id)
        .join(Member, Member.business_owner_id == Match.user_id)
        .where(
            Match.matched_at >= cutoff,
            Member.is_active.is_(True),
            Member.immediate_alerts_enabled.is_(True),
            Member.email_suppressed_at.is_(None),
        )
        .order_by(Match.matched_at)
    ).all()
    rows = [
        *rows,
        *[(m, a, u) for m, a, u in member_rows if not already_sent(db, u.id, a.id)],
    ]

    # The urgency test is in Python rather than SQL because an admin's
    # correction overrides the model's judgement, and `effective_urgency` is
    # a property rather than a column.
    # Quiet hours hold an urgent alert rather than drop it: it stays
    # unsent, so it goes when they end (while still under IMMEDIATE_MAX_AGE)
    # or in the next digest (app/alerts/schedule.py).
    from app.alerts.schedule import in_quiet_hours

    urgent = [
        (match, article, user)
        for match, article, user in rows
        if worth_an_immediate(article) and not in_quiet_hours(user)
    ]

    stats.considered = len(urgent)
    if not urgent:
        return stats

    log.info("immediate alerts starting", extra={"count": len(urgent)})

    for match, article, user in urgent:
        who_id, who_email, who_article = user.id, user.email, article.id
        try:
            send_immediate_to(db, user, match, article, provider, stats)
        except EmailError:
            db.rollback()
            raise
        except Exception as exc:
            db.rollback()
            stats.failed += 1
            stats.errors.append((who_email, f"{type(exc).__name__}: {exc}"[:200]))
            log.error(
                "immediate alert failed",
                extra={
                    "user_id": who_id,
                    "article_id": who_article,
                    "detail": f"{type(exc).__name__}: {exc}"[:300],
                },
            )

    _record_event(db, stats, "immediate")
    log.info("immediate alerts finished", extra={"result": stats.summary_line()})
    return stats


def _record_event(db: Session, stats: SendStats, kind: str) -> None:
    now = dt.datetime.now(dt.UTC)
    db.add(
        PipelineEvent(
            run_id=f"{kind}-{now:%Y%m%d%H%M%S}",
            stage=PipelineStage.ALERTED,
            count=stats.sent,
            occurred_at=now,
            detail={
                "kind": kind,
                "considered": stats.considered,
                "items": stats.items,
                "failed": stats.failed,
                "suppressed": stats.suppressed,
                "nothing_to_say": stats.skipped_nothing_to_say,
            },
        )
    )
    db.commit()


def suppress(db: Session, user: User, reason: str) -> None:
    """Stop emailing this user. Used by unsubscribe and by bounce handling."""
    user.email_suppressed_at = dt.datetime.now(dt.UTC)
    user.email_suppressed_reason = reason[:40]
    db.commit()
    log.info("email suppressed", extra={"user_id": user.id, "reason": reason})

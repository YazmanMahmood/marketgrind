"""Storing what a platform's API returned, against the account it came from.

The join between the two halves of §5. Discovery proved which accounts
belong to a company; this reads the ones a platform will lawfully let us
read, and writes the posts where the analysis step can find them.

**Only verified accounts are collected from.** An account nobody has shown
belongs to the company is not collected from at all, because the point of
collecting is to say "your competitor announced this" -- and that sentence
is worthless, or worse than worthless, if the account was a guess.

**Only platforms that permit it.** `platforms.py` holds the per-platform
answer and four of the five say no. This module asks that table rather than
carrying its own opinion, so a platform's terms changing is a one-line edit
in one file rather than a search through the collector.

**Nothing is paid for silently.** `Report` carries the quota spent, so a run
against a metered API can be costed rather than estimated.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

import re

from app import countries
from app.logging import get_logger
from app.models.enums import SocialPlatform, SocialVerification
from app.models.social import CompanySocialProfile, SocialPost
from app.models.user import TrackedCompany
from app.social import browser, instagram, platforms, youtube

log = get_logger("social")


@dataclass
class Report:
    """What one collection pass did, and what it could not do."""

    collected: int = 0
    new: int = 0
    units_spent: int = 0
    #: One line per account we could not read, and why. Not errors: a
    #: platform that forbids collection is behaving exactly as recorded.
    skipped: list[str] = field(default_factory=list)

    def note(self, profile: CompanySocialProfile, why: str) -> None:
        self.skipped.append(f"{profile.platform.value}/{profile.handle}: {why}")


def collectable_profiles(db: Session, company: TrackedCompany) -> list[CompanySocialProfile]:
    """This company's accounts that may lawfully be read.

    Verified, and on a platform that offers a method. Everything else is
    left alone and reported rather than attempted.
    """
    rows = db.scalars(
        select(CompanySocialProfile).where(
            CompanySocialProfile.tracked_company_id == company.id,
            CompanySocialProfile.verification == SocialVerification.DECLARED,
        )
    )
    return [row for row in rows if platforms.readable(platforms.by_key(row.platform))]


#: An @mention: another account named inside a caption. For a business in a
#: strict region that is another person's handle, and is not stored.
_MENTION = re.compile(r"(?<![\w.])@[\w.]{2,30}")


def scrub_personal(text: str | None) -> str | None:
    """A caption with every @mention replaced by a plain marker.

    What the post says is kept; who it names is not. "Thanks @imran_khan for
    the visit" becomes "Thanks [account] for the visit", which still tells
    the analysis step there was a visit.
    """
    if not text:
        return text
    return _MENTION.sub("[account]", text)


def strict_for(profile: CompanySocialProfile) -> bool:
    """Whether the business watching this account is in a region where other
    people's handles must not be stored (`countries.STRICT_PERSONAL_DATA`).

    Walks profile -> company -> user -> business profile; any missing link
    reads as not strict, which is the pre-Stage-1 behaviour for every row.
    """
    company = getattr(profile, "company", None)
    user = getattr(company, "user", None)
    business = getattr(user, "profile", None)
    return countries.strict_personal_data(getattr(business, "country", None))


def store(db: Session, profile: CompanySocialProfile, uploads) -> int:
    """Write uploads against one account. Returns how many are new.

    Idempotent on `(profile, platform_post_id)`. A second pass over a
    channel that has published nothing new writes nothing, which is what
    lets this run on a schedule without the row count climbing forever.

    An existing post has its title and description refreshed -- a company
    does edit a description after publishing -- but keeps `analysed_at`,
    because a re-read is not a reason to pay to reason about it again.

    Nothing stored names another person: no collector here carries
    commenters or authors (the dataclasses have no such field, and
    tests/test_social_instagram.py holds them to that), and for a business
    in a strict region the @mentions inside a caption go too.
    """
    if not uploads:
        return 0

    scrub = scrub_personal if strict_for(profile) else (lambda text: text)
    now = dt.datetime.now(dt.UTC)
    existing = {
        row.platform_post_id: row
        for row in db.scalars(
            select(SocialPost).where(SocialPost.profile_id == profile.id)
        )
    }

    new = 0
    for upload in uploads:
        row = existing.get(upload.post_id)
        if row is not None:
            row.title = scrub(upload.title) or row.title
            row.body = scrub(upload.description) or row.body
            _apply_counts(row, upload)
            continue
        post = SocialPost(
            profile_id=profile.id,
            platform_post_id=upload.post_id,
            url=upload.url,
            title=scrub(upload.title) or None,
            body=scrub(upload.description) or None,
            published_at=upload.published_at,
            collected_at=now,
        )
        _apply_counts(post, upload)
        db.add(post)
        new += 1

    profile.verified_at = profile.verified_at or now
    db.commit()
    return new


def _apply_counts(row: SocialPost, upload) -> None:
    """Refresh the engagement counts on a stored post.

    Deliberately overwritten on every pass, unlike `analysed_at`. The counts
    are the one thing here that is *supposed* to move: a view count frozen at
    whatever it was the day we first saw the video is not a trend, it is a
    fossil, and `app/social/engagement.py` would be comparing the age of our
    rows rather than the reach of their posts.

    A count the API did not return leaves the stored one alone rather than
    nulling it. The usual cause is a statistics call that failed or was
    refused for quota, and throwing away a figure collected last week
    because this week's call did not land would lose history to a hiccup.
    """
    for attribute in ("view_count", "like_count", "comment_count"):
        value = getattr(upload, attribute, None)
        if value is not None:
            setattr(row, attribute, value)


def for_company(db: Session, company: TrackedCompany, client=None) -> Report:
    """Collect every account of this company's that we may read."""
    report = Report()

    for profile in collectable_profiles(db, company):
        if profile.platform is SocialPlatform.LINKEDIN:
            # Only reachable here when the operator switched browser
            # collection on; `collectable_profiles` asked the table.
            rendered = browser.collect(profile.url)
            if not rendered.ok:
                report.note(profile, rendered.limitation)
                continue
            report.collected += len(rendered.posts)
            report.new += store(db, profile, rendered.posts)
            continue

        if profile.platform is SocialPlatform.INSTAGRAM:
            # Only reachable when the operator switched the guest reader on;
            # `collectable_profiles` asked the table.
            read = instagram.collect(profile.handle)
            if read.account_id and not profile.platform_account_id:
                profile.platform_account_id = read.account_id[:120]
                db.commit()
            if not read.ok:
                report.note(profile, read.limitation)
                continue
            report.collected += len(read.posts)
            report.new += store(db, profile, read.posts)
            continue

        if profile.platform is not SocialPlatform.YOUTUBE:
            # The table says this platform is collectable but nothing here
            # knows how yet. Worth saying out loud rather than passing over
            # in silence: it means a collector is owed, not that the
            # platform refused.
            report.note(profile, "no collector is built for this platform yet")
            continue

        result = youtube.collect(
            profile.handle, channel_id=profile.platform_account_id, client=client
        )
        report.units_spent += result.units_spent

        # Even a failed lookup may have resolved the channel id, and storing
        # it makes the next attempt cheaper.
        if result.channel_id and not profile.platform_account_id:
            profile.platform_account_id = result.channel_id[:120]
            db.commit()

        if not result.ok:
            report.note(profile, result.limitation)
            continue

        report.collected += len(result.uploads)
        report.new += store(db, profile, result.uploads)

    # Platforms we verified an account on but may not read. Reported so the
    # interface can explain an empty panel instead of leaving it blank.
    for profile in db.scalars(
        select(CompanySocialProfile).where(
            CompanySocialProfile.tracked_company_id == company.id,
            CompanySocialProfile.verification == SocialVerification.DECLARED,
        )
    ):
        platform = platforms.by_key(profile.platform)
        limitation = platforms.limitation_for(platform)
        if limitation:
            report.note(profile, limitation)

    log.info(
        "social collection finished",
        extra={
            "company": company.name,
            "new": report.new,
            "units": report.units_spent,
        },
    )
    return report


def recent(db: Session, company: TrackedCompany, limit: int = 20) -> list[SocialPost]:
    """This company's collected posts, newest first."""
    return list(
        db.scalars(
            select(SocialPost)
            .join(CompanySocialProfile)
            .where(CompanySocialProfile.tracked_company_id == company.id)
            .order_by(SocialPost.published_at.desc().nullslast())
            .limit(limit)
        )
    )

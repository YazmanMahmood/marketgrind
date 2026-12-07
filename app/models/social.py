"""Social accounts belonging to companies we watch.

One row is one account on one platform, attached to one tracked company,
with the evidence that it is theirs.

**The evidence is the point.** `evidence_url` is the page the link was found
on -- the company's own website -- and it is NOT NULL for a declared row, in
the same way `company_developments.article_id` is. A claim that cannot name
where it came from cannot be stored, so the interface can always answer "how
do you know this is their account?" with a link a reader can open.

**Nothing here has been collected from.** This table records *which* pages
exist and that they are genuinely the company's. Reading what those pages
say is a separate job with separate rules, and `app/social/platforms.py`
records, per platform, whether a lawful method for it exists at all. Four of
the five say no today.

Scoped through `tracked_companies`, so a row dies with the company and the
company dies with the user. One business's view of a competitor never
reaches another's screen.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, vocab
from app.models.enums import (
    DevelopmentKind,
    SocialPlatform,
    SocialVerification,
    Verification,
)


class CompanySocialProfile(TimestampMixin, Base):
    """One company's account on one platform."""

    __tablename__ = "company_social_profiles"
    __table_args__ = (
        # One account per platform per company. Finding the same page twice
        # -- a homepage that links its Facebook in the header and again in
        # the footer -- is one account, not two.
        UniqueConstraint(
            "tracked_company_id", "platform", "handle",
            name="uq_company_social_account",
        ),
        Index("ix_company_social_profiles_platform", "platform"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tracked_company_id: Mapped[int] = mapped_column(
        ForeignKey("tracked_companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    platform: Mapped[SocialPlatform] = mapped_column(
        vocab(SocialPlatform, "social_platform"), nullable=False
    )
    #: The account name as the platform spells it: "LuckyCementLtd". Kept
    #: apart from the URL because it is what a later API call would need,
    #: and because two spellings of one URL are one handle.
    handle: Mapped[str] = mapped_column(String(120), nullable=False)
    #: The canonical page address, one spelling per account.
    url: Mapped[str] = mapped_column(Text, nullable=False)

    verification: Mapped[SocialVerification] = mapped_column(
        vocab(SocialVerification, "social_verification"),
        nullable=False,
        default=SocialVerification.UNVERIFIED,
        index=True,
    )
    #: Where we saw the company claim this account -- their own page. The
    #: reason a reader can check our working rather than take our word.
    #: Null only for a row that is not DECLARED.
    evidence_url: Mapped[str | None] = mapped_column(Text)
    #: Why we believe it, in a sentence the interface can print as-is.
    evidence_note: Mapped[str | None] = mapped_column(Text)
    #: 0 to 1. Not a probability -- a reading of how direct the evidence is.
    confidence: Mapped[float | None] = mapped_column(Numeric(4, 3))

    discovered_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    #: When the evidence was last seen to still hold. A company can take a
    #: link down, and a verification from a year ago is a weaker claim than
    #: one from this morning.
    verified_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    company: Mapped["TrackedCompany"] = relationship(  # noqa: F821
        back_populates="social_profiles"
    )

    #: The platform's own id for this account, once resolved. A YouTube
    #: handle can be changed by its owner; the channel id cannot, so this is
    #: what collection keys on. Also saves a lookup per pass, which on a
    #: metered API is the difference between two quota units and one.
    platform_account_id: Mapped[str | None] = mapped_column(String(120))

    posts: Mapped[list["SocialPost"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan"
    )

    @property
    def is_verified(self) -> bool:
        return self.verification is SocialVerification.DECLARED


class SocialPost(TimestampMixin, Base):
    """One public post, collected through a platform's own API.

    **Everything here arrived by a route the platform publishes.** Nothing is
    scraped, no page is fetched that a platform did not offer an endpoint
    for, and a platform with no such endpoint simply has no rows -- which is
    the honest outcome and the one §5 asks for.

    `url` is the post as a reader can open it, and `platform_post_id` is what
    makes a second collection pass idempotent. Both matter for the same
    reason every other claim in this product carries a link: an analysis of
    what a competitor is doing has to be checkable against the thing they
    actually published.

    Metrics are nullable because platforms differ in what they expose and in
    what they expose to whom. A missing view count is missing, not zero, and
    a chart that cannot tell those apart is a chart that lies.
    """

    __tablename__ = "social_posts"
    __table_args__ = (
        # One row per post per account. Collection runs on a schedule and
        # overlaps; the second pass must update rather than duplicate.
        UniqueConstraint(
            "profile_id", "platform_post_id", name="uq_social_post_identity"
        ),
        Index("ix_social_posts_published", "profile_id", "published_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("company_social_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    #: The platform's id for the post: a YouTube video id, and whatever the
    #: equivalent is elsewhere.
    platform_post_id: Mapped[str] = mapped_column(String(120), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    view_count: Mapped[int | None] = mapped_column(Integer)
    like_count: Mapped[int | None] = mapped_column(Integer)
    comment_count: Mapped[int | None] = mapped_column(Integer)

    collected_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    #: Set when the analysis step has read this post, so a pass does not pay
    #: to reason about the same upload twice. Null means not yet analysed.
    analysed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    profile: Mapped[CompanySocialProfile] = relationship(back_populates="posts")
    findings: Mapped[list["SocialFinding"]] = relationship(
        back_populates="post", cascade="all, delete-orphan"
    )


class SocialFinding(TimestampMixin, Base):
    """Something a competitor said about itself, read out of its own post.

    The social half of `CompanyDevelopment`, and it keeps that table's one
    structural promise: `social_post_id` is NOT NULL, so a finding with
    nothing behind it cannot be written. The claim and the thing the company
    actually published are inseparable at the schema level rather than by
    convention, which is what makes "how do you know?" always answerable.

    **A separate table rather than a nullable `article_id`.** A post is not
    an article -- it has no publisher, no byline and no editorial distance,
    and `company_developments.article_id` being NOT NULL is load-bearing in
    that table's docstring, its API contract and its unique constraint.
    Weakening it so a second kind of source could share the row would have
    traded a guarantee for a join. The two share `DevelopmentKind`, which is
    what makes them straightforward to show on one timeline.

    **What a company says about itself is not what a newspaper says about
    it.** A press post is first-party and promotional: it is excellent
    evidence that a product was launched and poor evidence that the launch
    went well. `verification` carries the same REPORTED/ASSESSED split as a
    development, but even a REPORTED finding here means "they said this",
    never "this is so". The interface has to say whose claim it is.
    """

    __tablename__ = "social_findings"
    __table_args__ = (
        # One finding per post per kind. Analysis re-runs; a second pass over
        # the same upload must not double the list.
        UniqueConstraint(
            "social_post_id", "kind", name="uq_social_finding_scope"
        ),
        Index("ix_social_findings_company_kind", "tracked_company_id", "kind"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    #: Denormalised from the post's profile. Every read of this table is
    #: "what has this competitor been saying", and routing that through two
    #: joins to reach the company would make the common query the awkward
    #: one. The cascade still arrives through the post.
    tracked_company_id: Mapped[int] = mapped_column(
        ForeignKey("tracked_companies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    #: Not nullable. See the class docstring: this is the whole design.
    social_post_id: Mapped[int] = mapped_column(
        ForeignKey("social_posts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    kind: Mapped[DevelopmentKind] = mapped_column(
        vocab(DevelopmentKind, "development_kind"), nullable=False, index=True
    )
    verification: Mapped[Verification] = mapped_column(
        vocab(Verification, "development_verification"),
        nullable=False,
        default=Verification.REPORTED,
    )
    #: One line, in the product's own words. Never the company's own
    #: marketing copy, which is written to be repeated.
    headline: Mapped[str] = mapped_column(String(300), nullable=False)
    #: The words from the post that support it, copied exactly. Checked
    #: against the post before the row is written, so a sentence the model
    #: composed never reaches the database.
    evidence: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(String(120))
    occurred_on: Mapped[dt.date | None] = mapped_column(Date)

    post: Mapped[SocialPost] = relationship(back_populates="findings")
    company: Mapped["TrackedCompany"] = relationship()  # noqa: F821

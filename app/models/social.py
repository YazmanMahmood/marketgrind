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
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, vocab
from app.models.enums import SocialPlatform, SocialVerification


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

    @property
    def is_verified(self) -> bool:
        return self.verification is SocialVerification.DECLARED

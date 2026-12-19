"""Users, what they want to hear about, and the business profile the impact
estimator works from.

The business profile deliberately uses separate numeric columns for the cost
mix rather than one JSON blob. The Phase 8 formulas read these directly, and a
typo in a JSON key should not be able to silently produce a wrong rupee figure.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Index,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.countries import DEFAULT_COUNTRY, DEFAULT_CURRENCY
from app.models.base import Base, TimestampMixin, vocab
from app.models.enums import (
    CompanyVerification,
    BusinessSize,
    BusinessType,
    CompanyRelationship,
    CompetitorScale,
    CompetitorType,
    EvidenceLevel,
    DevelopmentKind,
    RevenueRange,
    Topic,
    Verification,
    WatchStatus,
)


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False, index=True)
    # Argon2 or bcrypt hash. The plain password is never stored, never logged
    # and never leaves the request that set it.
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    company_name: Mapped[str | None] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(40))

    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_admin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    email_verified_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    #: The account whose business this one reads, when it is a team member
    #: (app/users/teams.py). Null for an owner or a reader on their own.
    business_owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    #: "member" when on someone's team; null otherwise.
    team_role: Mapped[str | None] = mapped_column(String(10))
    #: The Telegram chat urgent alerts also go to, once the reader connected
    #: it by sending the bot a one-time code (app/alerts/telegram.py).
    telegram_chat_id: Mapped[int | None] = mapped_column(BigInteger)
    telegram_link_code: Mapped[str | None] = mapped_column(String(16), index=True)
    telegram_link_expires_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    business_owner: Mapped["User | None"] = relationship(
        remote_side="User.id", foreign_keys=[business_owner_id]
    )
    #: The end of the reader's current visit to the app, and of the one
    #: before it. "New since your last visit" is read from these; see
    #: app/users/visits.py.
    last_visit_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    previous_visit_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    #: When the matcher last dropped this reader's cached briefs because a
    #: high-urgency story landed on their companies or materials. At most
    #: once in six hours; see app/analysis/refresh.py.
    briefs_invalidated_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    # -- delivery preferences ----------------------------------------------
    # Hour of the day, Pakistan time, when the digest is sent.
    digest_hour: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=8)
    #: "daily" or "weekly", the weekday a weekly digest goes (0 is Monday),
    #: the sections it carries (null: all), and quiet hours for urgent
    #: alerts. All on the business's clock (app/alerts/schedule.py).
    #: Weekly-brief share links carry this number in their signed purpose;
    #: "Stop sharing" raises it, so every link issued before stops working
    #: (app/users/weekly_brief.py). `brief_shared_at` is when the newest link
    #: was made, so the page knows one may still be live.
    brief_share_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    brief_shared_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    digest_frequency: Mapped[str] = mapped_column(String(10), nullable=False, default="daily", server_default="daily")
    digest_weekday: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0, server_default="0")
    digest_sections: Mapped[list | None] = mapped_column(JSONB)
    quiet_start: Mapped[int | None] = mapped_column(SmallInteger)
    quiet_end: Mapped[int | None] = mapped_column(SmallInteger)
    digest_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # High-urgency items are emailed the moment they are analysed. A user who
    # finds that too noisy can turn it off without losing the digest.
    immediate_alerts_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )
    # Dark or light. Null means follow the browser's system preference.
    theme: Mapped[str | None] = mapped_column(String(10))

    # -- email suppression --------------------------------------------------
    # One switch for every reason we must stop emailing somebody: they
    # unsubscribed, the address hard-bounced, they marked us as spam. One
    # mechanism means one check in the send path, which is the check that
    # must never be forgotten.
    email_suppressed_at: Mapped[dt.datetime | None] = mapped_column(
        DateTime(timezone=True), index=True
    )
    email_suppressed_reason: Mapped[str | None] = mapped_column(String(40))

    profile: Mapped["BusinessProfile | None"] = relationship(
        back_populates="user", cascade="all, delete-orphan", uselist=False
    )
    topics: Mapped[list["UserTopic"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    companies: Mapped[list["TrackedCompany"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    cities: Mapped[list["UserCity"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("digest_hour >= 0 AND digest_hour <= 23", name="digest_hour_valid"),
    )

    def __repr__(self) -> str:
        return f"<User {self.id} {self.email}>"


class BusinessProfile(TimestampMixin, Base):
    """What the impact estimator needs to know about a business.

    The cost mix percentages should add up to roughly 100, but the database
    does not force it -- a user who types 95 should get a slightly conservative
    estimate, not a validation error that stops them finishing onboarding. The
    formulas note the shortfall in their assumptions instead.
    """

    __tablename__ = "business_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )

    industry: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    size: Mapped[BusinessSize] = mapped_column(
        vocab(BusinessSize, "business_size"), nullable=False, default=BusinessSize.SMALL
    )
    revenue_range: Mapped[RevenueRange] = mapped_column(
        vocab(RevenueRange, "revenue_range"), nullable=False, default=RevenueRange.UNDISCLOSED
    )

    # -- which market this business is in -----------------------------------
    # ISO 3166-1 alpha-2 and ISO 4217. Pakistan and the rupee for everyone
    # today -- it is the only launched market -- but stored per business
    # rather than assumed, so a Gulf market needs sources and a form option
    # rather than a migration. `app/countries.py` is the table.
    #
    # Indexed because "every business in this country" is the question a
    # second market makes routine: which sources to collect for, which
    # digests to send, which figures to total.
    country: Mapped[str] = mapped_column(
        String(2),
        nullable=False,
        default=DEFAULT_COUNTRY,
        server_default=DEFAULT_COUNTRY,
        index=True,
    )
    # Denormalised from the country on purpose. A business can keep its books
    # in a currency its country does not issue -- a Karachi exporter pricing
    # in dollars -- and when that day comes this column already holds the
    # answer instead of the country table being quietly wrong.
    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default=DEFAULT_CURRENCY,
        server_default=DEFAULT_CURRENCY,
    )

    # Optional, and more precise than the range when the user will give it.
    # The estimator prefers this and falls back to the midpoint of the range.
    # Denominated in this business's own `currency`, which is why the column
    # no longer names one.
    monthly_revenue: Mapped[float | None] = mapped_column(Numeric(18, 2))

    # -- cost mix, as percentages of total monthly cost --------------------
    pct_raw_materials: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False, default=0)
    pct_fuel_transport: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False, default=0)
    pct_energy: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False, default=0)
    pct_labour: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False, default=0)
    pct_other: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False, default=0)

    # -- exposure ----------------------------------------------------------
    # What share of raw materials is imported, and what share of total cost is
    # settled in dollars. These two drive the exchange-rate formula.
    pct_imported_materials: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False, default=0)
    pct_usd_exposure: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False, default=0)
    has_foreign_debt: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Outstanding borrowings, in this business's own currency. Null means
    # "not told us", which is a different thing from zero and is treated
    # differently: zero means a policy-rate decision costs this business
    # nothing, and null means we decline to say. Nothing else in the schema
    # can stand in for it -- a cost mix says what a business spends, not what
    # it owes -- so without this the interest-rate formula has no honest
    # answer at all.
    borrowings: Mapped[float | None] = mapped_column(Numeric(18, 2))

    main_products: Mapped[str | None] = mapped_column(Text)
    main_materials: Mapped[str | None] = mapped_column(Text)

    # -- business identity --------------------------------------------------
    # What the business calls itself, which decides what we lead with. A
    # startup and a family trading firm can be the same size and want
    # completely different things from this product.
    business_type: Mapped[BusinessType | None] = mapped_column(
        vocab(BusinessType, "business_type")
    )
    # In the owner's own words. The single most useful free-text field we have:
    # it is what a reader would say if asked "what do you do", and it carries
    # detail no dropdown reaches.
    description: Mapped[str | None] = mapped_column(Text)
    # Where the business actually is. Distinct from user_cities, which is
    # everywhere it operates: a Lahore firm with a Karachi warehouse has one
    # home and two cities.
    primary_city: Mapped[str | None] = mapped_column(String(120), index=True)
    # The IANA zone this business keeps its hours in. Set from the city at
    # onboarding, changeable in settings; null means the country's default,
    # which `app.timezones.zone_name_for` resolves. Per business rather than
    # per country because the United States and Australia span several.
    timezone: Mapped[str | None] = mapped_column(String(64))

    website: Mapped[str | None] = mapped_column(String(300))
    registration_no: Mapped[str | None] = mapped_column(String(80))
    year_established: Mapped[int | None] = mapped_column(SmallInteger)
    employee_count: Mapped[int | None] = mapped_column(Integer)

    # -- operations ---------------------------------------------------------
    # The industry-specific answers, keyed by the field names in
    # app/business/industries.py. JSON because the questions differ per
    # industry and adding one must not mean a migration -- these are read for
    # context and for keyword matching, never for arithmetic. Anything a rupee
    # figure depends on has its own typed column above.
    operations: Mapped[dict | None] = mapped_column(JSONB)

    # Extra terms this user asked us to watch for, comma separated. Theirs,
    # not ours: a tender keyword or a customer's name that no taxonomy covers.
    monitoring_keywords: Mapped[str | None] = mapped_column(Text)

    onboarding_completed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(back_populates="profile")
    #: The markets beyond its own that this business sells into or buys
    #: from. The home country is `country` and is not repeated here.
    markets: Mapped[list["BusinessMarket"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan"
    )

    @property
    def market_codes(self) -> tuple[str, ...]:
        """Every market this business follows, its own first."""
        own = (self.country or "").upper()
        others = sorted({row.country.upper() for row in self.markets} - {own})
        return (own, *others) if own else tuple(others)

    __table_args__ = tuple(
        CheckConstraint(f"{column} >= 0 AND {column} <= 100", name=f"{column}_is_a_percentage")
        for column in (
            "pct_raw_materials",
            "pct_fuel_transport",
            "pct_energy",
            "pct_labour",
            "pct_other",
            "pct_imported_materials",
            "pct_usd_exposure",
        )
    )

    @property
    def currency_symbol(self) -> str:
        """What a money figure for this business is written with.

        A property rather than a column: it is derived, and storing it would
        make it possible for the symbol and the currency to disagree. The
        settings form reads it so its labels stop saying "(Rs)" to everyone.
        """
        from app.countries import by_code, country_for_currency

        market = country_for_currency(self.currency) or by_code(self.country)
        return market.currency_symbol

    @property
    def cost_mix_total(self) -> float:
        """Should be near 100. The estimator reports it among its assumptions.

        Each part is coerced rather than added directly. The column defaults
        are applied on INSERT, so a profile that has been built in Python but
        not yet flushed has nulls in them -- and a settings page that raises a
        TypeError because the row has not reached the database yet would be a
        silly way to lose a form.
        """
        return float(
            sum(
                float(value or 0)
                for value in (
                    self.pct_raw_materials,
                    self.pct_fuel_transport,
                    self.pct_energy,
                    self.pct_labour,
                    self.pct_other,
                )
            )
        )


class BusinessMarket(Base):
    """One more market a business operates in.

    A Pakistani exporter selling into the UAE and the UK wants the news of
    all three; its costs stay in rupees. Matching reads articles from every
    market in the set (app/alerts/matching.py); nothing else changes.
    """

    __tablename__ = "business_markets"

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("business_profiles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    #: ISO 3166-1 alpha-2, a code `app/countries.py` knows.
    country: Mapped[str] = mapped_column(String(2), nullable=False, index=True)

    profile: Mapped[BusinessProfile] = relationship(back_populates="markets")

    __table_args__ = (
        UniqueConstraint("profile_id", "country", name="uq_business_markets_profile_country"),
    )


class UserTopic(Base):
    """A topic this user wants alerts about."""

    __tablename__ = "user_topics"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    topic: Mapped[Topic] = mapped_column(vocab(Topic, "user_topic"), nullable=False, index=True)

    user: Mapped[User] = relationship(back_populates="topics")

    __table_args__ = (UniqueConstraint("user_id", "topic"),)


class UserCity(Base):
    """A city this user operates in, for local disruption alerts."""

    __tablename__ = "user_cities"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    city: Mapped[str] = mapped_column(String(120), nullable=False, index=True)

    user: Mapped[User] = relationship(back_populates="cities")

    __table_args__ = (UniqueConstraint("user_id", "city"),)


class TrackedCompany(TimestampMixin, Base):
    """A competitor, customer or supplier this user watches.

    `status` carries the rule that keeps this feature honest. A name the model
    proposed is SUGGESTED: a question we are asking, not a competitor. It is
    never counted in a watchlist, never matched against an article and never
    shown anywhere that would read as a claim, until a person confirms it. A
    rejected name is kept rather than deleted, so we stop proposing it.
    """

    __tablename__ = "tracked_companies"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    # Matched against ArticleCompany.normalized_name, so punctuation and
    # "Ltd" versus "Limited" do not decide whether an alert fires.
    normalized_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    psx_symbol: Mapped[str | None] = mapped_column(String(20))
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # -- what it is, and whether anybody has agreed it belongs here ---------
    relationship_type: Mapped[CompanyRelationship] = mapped_column(
        vocab(CompanyRelationship, "company_relationship"),
        nullable=False,
        default=CompanyRelationship.COMPETITOR,
    )
    status: Mapped[WatchStatus] = mapped_column(
        vocab(WatchStatus, "watch_status"),
        nullable=False,
        default=WatchStatus.CONFIRMED,
        index=True,
    )
    # Why the model proposed it, in its own words, shown beside the question.
    # A suggestion a user cannot evaluate is a suggestion they will ignore.
    suggestion_note: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    # -- what we know about it ----------------------------------------------
    # Only ever filled in by a person, or from an article that said so. There
    # is no column here that the model is free to populate from memory.
    website: Mapped[str | None] = mapped_column(String(300))
    sector: Mapped[str | None] = mapped_column(String(120))
    head_office: Mapped[str | None] = mapped_column(String(120))
    notes: Mapped[str | None] = mapped_column(Text)
    #: The team's own note and labels on this company (app/users/notes.py).
    #: Separate from `notes`, which the product writes.
    reader_note: Mapped[str | None] = mapped_column(Text)
    tags: Mapped[list | None] = mapped_column(JSONB)

    # -- how it competes, and what stands behind the claim that it does -----
    competitor_type: Mapped[CompetitorType] = mapped_column(
        vocab(CompetitorType, "competitor_type"),
        nullable=False,
        default=CompetitorType.UNKNOWN,
    )
    #: Whether this is a company the reader actually competes against, or a
    #: market leader shown for context. A separate axis from the type above:
    #: the type says *how* they compete, and said nothing about whether the
    #: reader is in the same fight at all. A six-van courier and Pakistan
    #: Post are both in logistics.
    scale: Mapped[CompetitorScale] = mapped_column(
        vocab(CompetitorScale, "competitor_scale"),
        nullable=False,
        default=CompetitorScale.UNKNOWN,
    )
    # OBSERVED means we have an article naming this company and can show it.
    # UNVERIFIED means the model proposed the name and we hold no record of
    # it. The interface sorts and labels on this, because "Groq is the
    # analysis engine, not the source of truth" has to be visible to the
    # person deciding.
    evidence_level: Mapped[EvidenceLevel] = mapped_column(
        vocab(EvidenceLevel, "competitor_evidence"),
        nullable=False,
        default=EvidenceLevel.UNVERIFIED,
        index=True,
    )
    # The article that named them, where there is one. A link the reader can
    # open, not a citation they have to take on trust.
    evidence_article_id: Mapped[int | None] = mapped_column(
        ForeignKey("articles.id", ondelete="SET NULL")
    )
    evidence_url: Mapped[str | None] = mapped_column(Text)
    evidence_snippet: Mapped[str | None] = mapped_column(Text)
    # 0-1. How well this candidate matches the business, from the overlap the
    # model assessed. Never presented as a probability of anything.
    confidence: Mapped[float | None] = mapped_column(Numeric(4, 3))
    location: Mapped[str | None] = mapped_column(String(160))
    # A cache that nothing ever filled. It was added as an optimisation for
    # watchlist pages and no code path ever incremented it, so every row read
    # zero however often a company appeared -- which on a page reads as "never
    # in the news" rather than "not counted". The competitor pages now count
    # through `matches` instead. Kept, not dropped, because dropping a column
    # is a one-way door and this one is about to be filled in properly; until
    # then nothing reads it.
    mention_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    #: The newest article in the corpus naming this company or an alias,
    #: written by the weekly verification pass. The page says "no news
    #: mention for N days" from it.
    last_mentioned_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    # -- the weekly check of the website (app/competitors/verification.py) --
    last_verified_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    verification_status: Mapped[CompanyVerification] = mapped_column(
        vocab(CompanyVerification, "company_verification"),
        nullable=False,
        default=CompanyVerification.UNCHECKED,
        server_default="UNCHECKED",
    )
    verification_note: Mapped[str | None] = mapped_column(String(300))
    #: Consecutive weekly checks the site did not answer. Reset by any
    #: answer, even one with the wrong name on it.
    unreachable_checks: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )

    user: Mapped[User] = relationship(back_populates="companies")
    aliases: Mapped[list["CompanyAlias"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )
    # The accounts this company has declared as its own. Cascades with the
    # company, which cascades with the user: one business's view of a
    # competitor never outlives the business.
    social_profiles: Mapped[list["CompanySocialProfile"]] = relationship(  # noqa: F821
        back_populates="company", cascade="all, delete-orphan"
    )
    developments: Mapped[list["CompanyDevelopment"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )

    __table_args__ = (UniqueConstraint("user_id", "normalized_name"),)

    @property
    def is_watched(self) -> bool:
        """Whether this name counts as something the user actually watches."""
        return self.status == WatchStatus.CONFIRMED and self.enabled


class CompanyNotice(TimestampMixin, Base):
    """Something a watched company put on its own website, in its own words.

    The gap this fills: a courier that suspends service in fourteen towns says
    so on its homepage, in a banner, hours before any newspaper writes about
    it -- and often no newspaper ever does. To a rival courier that notice is
    the most actionable thing published about them all week, and nothing in
    this product could see it. Newsroom collection reads press feeds; social
    collection reads a platform API; a homepage banner is neither.

    Its own table rather than a nullable `article_id` on company_developments,
    for the same reason `social_findings` is its own table: a development is
    defined by having an article behind it, and loosening that to admit a
    second kind of source would weaken the guarantee for the first.

    **`text` is their wording, never ours.** No model writes this. We fetched
    their page, took the notice, and kept the sentence -- so what a reader
    sees is what the company published, and the link lets them check it.

    `first_seen_at` and `last_seen_at` are the point of the shape. A notice is
    not an event at an instant; it is a condition that lasts. The pair says
    how long a disruption has been running, and a `last_seen_at` that stops
    advancing is how we learn it is over -- which is as useful as learning it
    began.
    """

    __tablename__ = "company_notices"

    id: Mapped[int] = mapped_column(primary_key=True)
    tracked_company_id: Mapped[int] = mapped_column(
        ForeignKey("tracked_companies.id", ondelete="CASCADE"), nullable=False, index=True
    )

    #: The page it was found on, so the claim can be checked.
    url: Mapped[str] = mapped_column(Text, nullable=False)
    #: Their words. Bounded because a banner is a banner; anything longer than
    #: this is a page we have mistaken for one.
    text: Mapped[str] = mapped_column(Text, nullable=False)
    #: A hash of the normalised text. What makes a daily pass idempotent: the
    #: same banner on Tuesday is the same notice, not a new one.
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)

    first_seen_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    last_seen_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    #: Set the first time a pass does not find it. Null while it is still up.
    gone_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    company: Mapped[TrackedCompany] = relationship()

    __table_args__ = (
        # One row per notice per company, which is what `fingerprint` is for.
        UniqueConstraint(
            "tracked_company_id", "fingerprint", name="uq_company_notice_text"
        ),
        Index("ix_company_notices_seen", "tracked_company_id", "last_seen_at"),
    )

    @property
    def still_up(self) -> bool:
        return self.gone_at is None


class CompanyDevelopment(TimestampMixin, Base):
    """Something a watched company was reported to have done.

    Every row has an article behind it and the sentence it was read from. That
    is not a convention, it is the whole design: there is no way to write a
    row here without a source, because `article_id` is not nullable and
    `evidence` is what the interface shows under the claim.

    `verification` separates the two kinds of statement this table holds. A
    REPORTED development is what the article said. An ASSESSED one is the
    model's reading of it -- "this looks like capacity expansion" -- and is
    labelled as an assessment wherever it appears. Nothing is stored that is
    neither, and nothing about revenue, market share or valuation is stored at
    all unless the article printed the figure.
    """

    __tablename__ = "company_developments"

    id: Mapped[int] = mapped_column(primary_key=True)
    tracked_company_id: Mapped[int] = mapped_column(
        ForeignKey("tracked_companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Not nullable, deliberately. A development with no article behind it
    # cannot be written, which is a stronger guarantee than a prompt.
    article_id: Mapped[int] = mapped_column(
        ForeignKey("articles.id", ondelete="CASCADE"), nullable=False, index=True
    )

    kind: Mapped[DevelopmentKind] = mapped_column(
        vocab(DevelopmentKind, "development_kind"), nullable=False, index=True
    )
    verification: Mapped[Verification] = mapped_column(
        vocab(Verification, "development_verification"),
        nullable=False,
        default=Verification.REPORTED,
    )
    # One line, in the product's own words. Never the publisher's.
    headline: Mapped[str] = mapped_column(String(300), nullable=False)
    # The sentence from the article that supports it. Shown with the claim.
    evidence: Mapped[str | None] = mapped_column(Text)
    # Where it happened, and when it takes effect, when the article says.
    location: Mapped[str | None] = mapped_column(String(120))
    occurred_on: Mapped[dt.date | None] = mapped_column(Date)
    # Any figure the article printed, with its unit. Never computed, never
    # estimated: if the article gave no number, this stays empty.
    amount: Mapped[float | None] = mapped_column(Numeric(18, 2))
    amount_unit: Mapped[str | None] = mapped_column(String(40))

    company: Mapped[TrackedCompany] = relationship(back_populates="developments")

    __table_args__ = (
        # One development per company per article per kind. A second pass over
        # the same article must not double the timeline.
        UniqueConstraint(
            "tracked_company_id", "article_id", "kind", name="uq_development_scope"
        ),
        Index("ix_company_developments_timeline", "tracked_company_id", "occurred_on"),
    )


class CompanyArticleRead(Base):
    """An article a pass has already read for a watched company.

    `company_developments` records what an article said a company did. It
    cannot record that an article said nothing -- and most articles that name
    a company say nothing about what it did. With only the developments table
    to consult, every such article looked unread on every pass, and the
    worker sent the same quiet article to the model every fifteen minutes
    for as long as it stayed in the window.

    A row here is written when the model has answered for this pair, whatever
    it answered. It is not written when the call failed: a rate-limited
    minute must not retire an article for good. Nothing a reader sees comes
    from this table; it only decides what we do not ask twice.
    """

    __tablename__ = "company_article_reads"

    tracked_company_id: Mapped[int] = mapped_column(
        ForeignKey("tracked_companies.id", ondelete="CASCADE"), primary_key=True
    )
    article_id: Mapped[int] = mapped_column(
        ForeignKey("articles.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    read_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CompanyAlias(Base):
    """Another name for a tracked company.

    "Lucky Cement", "Lucky Cement Limited" and "LUCK" are one company. Without
    aliases the match rate on Pakistani company names is poor, because outlets
    are inconsistent about suffixes and abbreviations.
    """

    __tablename__ = "company_aliases"

    id: Mapped[int] = mapped_column(primary_key=True)
    tracked_company_id: Mapped[int] = mapped_column(
        ForeignKey("tracked_companies.id", ondelete="CASCADE"), nullable=False
    )
    alias: Mapped[str] = mapped_column(String(200), nullable=False)
    normalized_alias: Mapped[str] = mapped_column(String(200), nullable=False, index=True)

    company: Mapped[TrackedCompany] = relationship(back_populates="aliases")

    __table_args__ = (UniqueConstraint("tracked_company_id", "normalized_alias"),)


class Session(Base):
    """A signed-in browser session.

    Sessions live in the database rather than only in a cookie so that signing
    out, or an admin deactivating an account, takes effect immediately instead
    of whenever the cookie happens to expire.
    """

    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    last_seen_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    ip_address: Mapped[str | None] = mapped_column(String(45))
    user_agent: Mapped[str | None] = mapped_column(String(300))

    user: Mapped[User] = relationship()


class BusinessBrief(TimestampMixin, Base):
    """The model's reading of a business, before anybody has agreed to it.

    The brief's rule for this is explicit: *show the generated profile to the
    user for review and correction; do not silently assume AI-generated
    information is correct.* That is enforced here rather than hoped for.

    Nothing in this table affects what a user is sent. Matching reads
    `business_profiles.monitoring_keywords` and `main_materials` -- the
    columns a person owns. A brief's keywords and commodities reach those
    columns only when somebody presses Accept, and `reviewed_at` records that
    they did. Until then this is a draft the product is showing its working
    on, and an unreviewed brief that is wrong costs the reader nothing.

    One row per user. A regenerated brief replaces the previous one, because a
    history of drafts nobody reviewed is not worth the storage.
    """

    __tablename__ = "business_briefs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )

    # -- what it read --------------------------------------------------------
    summary: Mapped[str | None] = mapped_column(Text)
    sub_industry: Mapped[str | None] = mapped_column(String(120))
    business_model: Mapped[str | None] = mapped_column(String(200))
    # Lists of plain strings: what this business depends on, what it buys, and
    # terms worth watching. Suggestions, until accepted.
    dependencies: Mapped[list | None] = mapped_column(JSONB)
    commodities: Mapped[list | None] = mapped_column(JSONB)
    keywords: Mapped[list | None] = mapped_column(JSONB)
    # [{"title": ..., "why": ...}]. Reasoning about a business, not claims
    # about the world, which is the one thing a model can do here without
    # evidence -- and it is labelled as our reading wherever it is shown.
    risks: Mapped[list | None] = mapped_column(JSONB)
    opportunities: Mapped[list | None] = mapped_column(JSONB)

    # -- provenance ----------------------------------------------------------
    model: Mapped[str | None] = mapped_column(String(120))
    charter_version: Mapped[str | None] = mapped_column(String(20))
    generated_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    # Null means nobody has looked at it yet. Nothing here is acted on until
    # this is set.
    reviewed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    # What the user actually took, so a second generation does not re-ask
    # about something they already accepted or declined.
    accepted: Mapped[dict | None] = mapped_column(JSONB)

    user: Mapped[User] = relationship()

    @property
    def awaiting_review(self) -> bool:
        return self.generated_at is not None and self.reviewed_at is None


class BusinessDependency(TimestampMixin, Base):
    """One thing this business says it depends on.

    The catalogue in `app/business/catalogue.py` proposes a list per industry.
    This table is what the owner did with it: kept, removed, or added
    something we never thought of. Their answer always wins, and `source`
    records where each row came from so the interface can say "we suggested
    this" without claiming the owner agreed.

    A removed row is kept with `enabled = False` rather than deleted. Deleting
    it would mean the industry default reappeared the next time the list was
    seeded, and a dependency somebody has dismissed coming back is the kind of
    thing that makes a product feel like it is not listening.
    """

    __tablename__ = "business_dependencies"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    #: Matches a catalogue slug where it came from there. A user-added
    #: dependency we have never heard of keeps its own slugified name.
    slug: Mapped[str] = mapped_column(String(80), nullable=False)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(20), nullable=False, default="material")
    unit: Mapped[str | None] = mapped_column(String(40))
    #: "industry" (seeded from the catalogue), "user" (they typed it) or
    #: "profile" (read out of what they told us at sign-up).
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="industry")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)

    __table_args__ = (
        UniqueConstraint("user_id", "slug", name="uq_business_dependency"),
    )

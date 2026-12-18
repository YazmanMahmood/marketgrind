"""Articles, the stories that group them, the facts pulled out of them, and
tenders.

The most important decision in this file: **an Article row has no column
containing the article's text.** The extracted body lives in a separate
`article_content` table. The legal rule is that we never show a user a full
article, and the reliable way to keep a rule like that is to make breaking it
structurally awkward -- any ordinary query, serializer or admin table that
selects an Article simply has no body to leak. Code that needs the text for
analysis must deliberately join to ArticleContent.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, vocab
from app.models.enums import (
    AnalysisStatus,
    Category,
    Direction,
    EventType,
    ExtractionStatus,
    Language,
    Sentiment,
    Topic,
    TranslationStatus,
    Urgency,
)


class Story(TimestampMixin, Base):
    """A real-world event, with the articles that reported it.

    Nine outlets covering one SBP decision is one story, not nine alerts. The
    article from the most credible source leads.
    """

    __tablename__ = "stories"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    # A normalised form of the title, used to decide whether an incoming
    # article belongs to an existing story.
    title_key: Mapped[str] = mapped_column(String(300), nullable=False, index=True)
    topic: Mapped[Topic | None] = mapped_column(vocab(Topic, "story_topic"), index=True)
    first_seen_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    last_seen_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    article_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    # The article shown as the face of the story: the most credible source.
    # use_alter breaks the circular dependency with articles.story_id so the
    # two tables can be created in either order.
    #
    # It is correct here and a trap in a migration. `metadata.create_all()`
    # honours it by emitting a separate ALTER once the whole schema exists;
    # Alembic's `op.create_table()` sees one table at a time and silently
    # drops a constraint it cannot place inline. The initial migration
    # carried this constraint that way and it never reached the database --
    # for thirteen revisions `stories` had no foreign keys at all. Migration
    # b6c04e9173da adds it with an explicit `op.create_foreign_key`, which is
    # the only way to express it there.
    lead_article_id: Mapped[int | None] = mapped_column(
        ForeignKey("articles.id", ondelete="SET NULL", use_alter=True)
    )

    articles: Mapped[list["Article"]] = relationship(
        back_populates="story", foreign_keys="Article.story_id"
    )


class Article(TimestampMixin, Base):
    """One item from one source. No body text here -- see the module docstring."""

    __tablename__ = "articles"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(
        ForeignKey("sources.id", ondelete="CASCADE"), nullable=False, index=True
    )
    story_id: Mapped[int | None] = mapped_column(
        ForeignKey("stories.id", ondelete="SET NULL"), index=True
    )

    # -- identity and de-duplication ---------------------------------------
    url: Mapped[str] = mapped_column(Text, nullable=False)
    # The URL after tracking parameters are stripped and the host lowercased.
    # Uniqueness is judged on this, so the same story arriving with a
    # utm_source tag is not collected twice.
    url_canonical: Mapped[str] = mapped_column(Text, nullable=False)
    url_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    # Hash of the extracted text: catches the same article republished at a
    # different URL.
    content_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    # Lowercased, punctuation-stripped title, for near-duplicate detection.
    title_key: Mapped[str] = mapped_column(String(300), nullable=False, index=True)

    # -- what we may show a user -------------------------------------------
    title: Mapped[str] = mapped_column(Text, nullable=False)
    published_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    fetched_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    # Our own summary, written by Groq. Never the publisher's words.
    summary: Mapped[str | None] = mapped_column(Text)
    # The English headline, when the original was not English. Kept beside the
    # original rather than replacing it: the original is what the publisher
    # wrote and what the link leads to, and an admin judging translation
    # quality needs to see both.
    title_translated: Mapped[str | None] = mapped_column(Text)

    # -- language ----------------------------------------------------------
    original_language: Mapped[Language] = mapped_column(
        vocab(Language, "article_language"), nullable=False, default=Language.UNKNOWN
    )
    translation_status: Mapped[TranslationStatus] = mapped_column(
        vocab(TranslationStatus, "article_translation_status"),
        nullable=False,
        default=TranslationStatus.NOT_NEEDED,
        index=True,
    )

    # -- the article's own text ---------------------------------------------
    # An RSS feed hands over a headline and a link, never the article. The
    # body has to be fetched from the publisher's page afterwards, politely
    # and on a budget, and this is the record of how that went.
    #
    # It is on the article rather than on ArticleContent deliberately: the
    # article row carries pipeline state and the content row carries text, and
    # a failed fetch has state but no text to hang it on.
    body_status: Mapped[ExtractionStatus] = mapped_column(
        vocab(ExtractionStatus, "article_body_status"),
        nullable=False,
        default=ExtractionStatus.PENDING,
        index=True,
    )
    body_attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    # Why it is not DONE, in words, for the admin page.
    body_error: Mapped[str | None] = mapped_column(String(200))

    # -- analysis ----------------------------------------------------------
    analysis_status: Mapped[AnalysisStatus] = mapped_column(
        vocab(AnalysisStatus, "article_analysis_status"),
        nullable=False,
        default=AnalysisStatus.PENDING,
        index=True,
    )
    analysis_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    analysed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    # Why the pre-filter dropped it, when it did. Surfaced in the admin portal
    # so an over-eager filter is visible rather than silent.
    prefilter_reason: Mapped[str | None] = mapped_column(String(120))

    # When matching last looked at this article. Set even when it matched
    # nobody -- "nobody wanted this" is a conclusion worth keeping, not one
    # to recompute every five minutes.
    match_attempted_at: Mapped[dt.datetime | None] = mapped_column(
        DateTime(timezone=True), index=True
    )

    pakistan_relevant: Mapped[bool | None] = mapped_column(Boolean, index=True)
    relevant: Mapped[bool | None] = mapped_column(Boolean, index=True)
    topic: Mapped[Topic | None] = mapped_column(vocab(Topic, "article_topic"), index=True)
    category: Mapped[Category | None] = mapped_column(vocab(Category, "article_category"))
    event_type: Mapped[EventType | None] = mapped_column(vocab(EventType, "article_event_type"))
    urgency: Mapped[Urgency | None] = mapped_column(vocab(Urgency, "article_urgency"), index=True)
    sentiment: Mapped[Sentiment | None] = mapped_column(vocab(Sentiment, "article_sentiment"))

    # -- admin corrections -------------------------------------------------
    # An admin's judgement beats the model's. These are kept in their own
    # columns rather than overwriting the fields above, so that the override
    # *rate* stays measurable -- that rate is the best cheap proxy we have for
    # how accurate the model is being.
    overridden_by_admin: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, index=True
    )
    override_topic: Mapped[Topic | None] = mapped_column(vocab(Topic, "article_override_topic"))
    override_urgency: Mapped[Urgency | None] = mapped_column(
        vocab(Urgency, "article_override_urgency")
    )
    override_summary: Mapped[str | None] = mapped_column(Text)
    override_relevant: Mapped[bool | None] = mapped_column(Boolean)
    override_note: Mapped[str | None] = mapped_column(Text)
    overridden_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    source: Mapped["Source"] = relationship("Source", lazy="joined")  # noqa: F821
    story: Mapped[Story | None] = relationship(back_populates="articles", foreign_keys=[story_id])
    content: Mapped["ArticleContent | None"] = relationship(
        back_populates="article", cascade="all, delete-orphan", uselist=False
    )
    companies: Mapped[list["ArticleCompany"]] = relationship(
        back_populates="article", cascade="all, delete-orphan"
    )
    cities: Mapped[list["ArticleCity"]] = relationship(
        back_populates="article", cascade="all, delete-orphan"
    )
    industries: Mapped[list["ArticleIndustry"]] = relationship(
        back_populates="article", cascade="all, delete-orphan"
    )
    facts: Mapped[list["ExtractedFact"]] = relationship(
        back_populates="article", cascade="all, delete-orphan"
    )

    __table_args__ = (
        # The feed query: recent, relevant, newest first.
        Index("ix_articles_relevant_published", "relevant", "published_at"),
        # The worker's queue query: what still needs analysing, oldest first.
        Index("ix_articles_analysis_queue", "analysis_status", "fetched_at"),
        # The extractor's queue: what still needs its body fetched.
        Index("ix_articles_body_queue", "body_status", "fetched_at"),
    )

    @property
    def has_body(self) -> bool:
        """Whether analysis will see the article or only its headline."""
        return self.body_status == ExtractionStatus.DONE

    @property
    def body_settled(self) -> bool:
        """Whether the extractor has finished with this article either way.

        Analysis waits for this. Sending an article to the model while its
        body is still on the way would spend the call on a headline and mark
        the article done, so the body would arrive to no purpose.
        """
        return self.body_status != ExtractionStatus.PENDING

    @property
    def display_title(self) -> str:
        """The headline a user sees: English where we have it.

        A reader in Karachi who asked for English alerts should not be sent an
        Urdu headline because the story happened to break in an Urdu paper.
        """
        return self.title_translated or self.title

    @property
    def effective_topic(self) -> Topic | None:
        """What the product acts on: the admin's correction, else the model's."""
        return self.override_topic or self.topic

    @property
    def effective_urgency(self) -> Urgency | None:
        return self.override_urgency or self.urgency

    @property
    def effective_summary(self) -> str | None:
        return self.override_summary or self.summary

    @property
    def effective_relevant(self) -> bool | None:
        return self.relevant if self.override_relevant is None else self.override_relevant

    def __repr__(self) -> str:
        return f"<Article {self.id} {self.title[:50]!r}>"


class ArticleContent(Base):
    """The extracted body text. Internal use only -- never rendered to a user.

    A separate table by design (see the module docstring). It also keeps wide
    text out of every query that only wants headlines.
    """

    __tablename__ = "article_content"

    article_id: Mapped[int] = mapped_column(
        ForeignKey("articles.id", ondelete="CASCADE"), primary_key=True
    )
    # As extracted by trafilatura, in the original language.
    body: Mapped[str | None] = mapped_column(Text)
    # The English version, when the original was not English. Internal too.
    body_translated: Mapped[str | None] = mapped_column(Text)
    char_count: Mapped[int | None] = mapped_column(Integer)
    extracted_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))

    article: Mapped[Article] = relationship(back_populates="content")


class ArticleCompany(Base):
    """A company Groq found mentioned in an article.

    normalized_name is what user watchlists are matched against, so a match
    does not depend on punctuation or on "Ltd" versus "Limited".
    """

    __tablename__ = "article_companies"

    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int] = mapped_column(
        ForeignKey("articles.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)

    article: Mapped[Article] = relationship(back_populates="companies")

    __table_args__ = (UniqueConstraint("article_id", "normalized_name"),)


class ArticleCity(Base):
    """A Pakistani city or province the article concerns.

    The basis of local disruption alerts: "the M-2 is closed at Sheikhupura"
    matters to a Lahore haulier and not to a Karachi importer.
    """

    __tablename__ = "article_cities"

    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int] = mapped_column(
        ForeignKey("articles.id", ondelete="CASCADE"), nullable=False
    )
    city: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    province: Mapped[str | None] = mapped_column(String(60), index=True)

    article: Mapped[Article] = relationship(back_populates="cities")

    __table_args__ = (UniqueConstraint("article_id", "city"),)


class ArticleIndustry(Base):
    """An industry the article affects, as judged by the model."""

    __tablename__ = "article_industries"

    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int] = mapped_column(
        ForeignKey("articles.id", ondelete="CASCADE"), nullable=False
    )
    industry: Mapped[str] = mapped_column(String(80), nullable=False, index=True)

    article: Mapped[Article] = relationship(back_populates="industries")

    __table_args__ = (UniqueConstraint("article_id", "industry"),)


class ExtractedFact(Base):
    """A number Groq read out of an article -- and only read, never computed.

    This table is the boundary in the architecture. The model's job ends here:
    it may report "petrol, up, 9.5, PKR per litre, effective 2026-12-01". Every
    rupee figure a user ever sees is then calculated by ordinary Python in
    app/impact/, from these rows plus that user's own business profile.

    Any field may be null. Missing facts make an estimate impossible, and the
    product says so rather than inventing one.
    """

    __tablename__ = "extracted_facts"

    # The price series behind a dependency is read by commodity over a date
    # window, which is what this index serves. Declared here as well as in
    # the migration that created it, because the two have to agree:
    # `alembic revision --autogenerate` compares the model against the
    # database, and an index the database has and the model does not is
    # proposed for deletion -- so the next autogenerated migration would
    # quietly have dropped the one thing making a dependency chart fast.
    __table_args__ = (
        Index("ix_extracted_facts_commodity_date", "commodity", "effective_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int] = mapped_column(
        ForeignKey("articles.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # What the number is about: "petrol", "diesel", "usd_pkr", "policy_rate",
    # "cement", "steel". Free text, because commodities are open-ended.
    commodity: Mapped[str | None] = mapped_column(String(80), index=True)
    direction: Mapped[Direction | None] = mapped_column(vocab(Direction, "fact_direction"))
    # The size of the change, or the new level. Numeric rather than float:
    # money and percentages must not drift.
    magnitude: Mapped[float | None] = mapped_column(Numeric(18, 4))
    # "PKR_per_litre", "percent", "PKR_per_USD", "percentage_points", "PKR_per_bag".
    unit: Mapped[str | None] = mapped_column(String(40))
    # The currency of the market the article came from, ISO 4217. Null only
    # on rows older than the column; `FactView.of` reads it and falls back
    # to the default, which is what every row was before.
    currency: Mapped[str | None] = mapped_column(String(3))
    # The values either side of the change, when the article states them.
    previous_value: Mapped[float | None] = mapped_column(Numeric(18, 4))
    new_value: Mapped[float | None] = mapped_column(Numeric(18, 4))
    effective_date: Mapped[dt.date | None] = mapped_column(Date)
    # The sentence this came from, so an admin can check the model's reading
    # against the source without opening the article.
    evidence: Mapped[str | None] = mapped_column(Text)

    article: Mapped[Article] = relationship(back_populates="facts")


class Tender(TimestampMixin, Base):
    """A procurement notice.

    A separate item type from an article, because a tender is an opportunity
    with a deadline rather than news, and is filtered and displayed differently.
    """

    __tablename__ = "tenders"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(
        ForeignKey("sources.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    url_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    organisation: Mapped[str | None] = mapped_column(String(300), index=True)
    reference_no: Mapped[str | None] = mapped_column(String(120))
    province: Mapped[str | None] = mapped_column(String(60), index=True)
    city: Mapped[str | None] = mapped_column(String(120), index=True)
    sector: Mapped[str | None] = mapped_column(String(120), index=True)
    published_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    closing_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    estimated_value: Mapped[float | None] = mapped_column(Numeric(18, 2))
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="PKR")
    # Anything the parser found but has no column for. Tender formats vary
    # wildly between the federal and provincial portals.
    extra: Mapped[dict | None] = mapped_column(JSONB)
    fetched_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ArticleImplication(Base):
    """Why one story matters to one kind of business, and what to do.

    Keyed by (story, segment): the segment is a hash of industry, business
    type and country, the only three things the model is told about a
    business, so every business in a segment shares the row and one call
    serves all of them. `why_it_matters` NULL is a stored "nothing useful
    to say": the question is not asked again and the page shows nothing.
    `basis` lists the extracted_facts ids the reading rested on; no figure
    outside them survives into the text. See app/analysis/implications.py.
    """

    __tablename__ = "article_implications"

    id: Mapped[int] = mapped_column(primary_key=True)
    story_id: Mapped[int] = mapped_column(
        ForeignKey("stories.id", ondelete="CASCADE"), nullable=False
    )
    segment_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    industry: Mapped[str] = mapped_column(String(80), nullable=False)
    business_type: Mapped[str | None] = mapped_column(String(40))
    country: Mapped[str] = mapped_column(String(2), nullable=False)
    why_it_matters: Mapped[str | None] = mapped_column(Text)
    what_to_watch: Mapped[str | None] = mapped_column(Text)
    suggested_actions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    basis: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    confidence: Mapped[str] = mapped_column(
        String(10), nullable=False, default="low", server_default="low"
    )
    model: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (UniqueConstraint("story_id", "segment_key"),)


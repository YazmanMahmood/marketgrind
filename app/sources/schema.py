"""The shape of config/sources.yaml, and the interface a source type must meet.

Keeping the source list in YAML rather than in the database means it is
reviewable in a pull request: adding a Pakistani newspaper is a visible diff,
not an invisible row. The database holds the *health* of each source; the YAML
holds its *definition*.

SourceType is the extension point the brief asks for. Today there are three
implementations -- RSS, HTML and PDF. A licensed social or official-API source
would be a fourth, added without touching the collector.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import Category, Language, SourceMethod


class SourceDef(BaseModel):
    """One entry in sources.yaml."""

    model_config = ConfigDict(extra="forbid")

    slug: str = Field(min_length=2, max_length=80)
    name: str = Field(min_length=2, max_length=160)
    domain: str = Field(min_length=4, max_length=160)
    tier: str = Field(pattern=r"^[0-9][a-z]?$")
    category: Category = Category.OTHER
    language: Language = Language.ENGLISH
    method: SourceMethod
    # The market this publication reports on, as an ISO 3166 code. A reader
    # is matched only against articles from their own market: a Saudi repo
    # rate is not a Faisalabad mill's news, and a NEPRA tariff is not a
    # Riyadh contractor's. Pakistan when absent, which is every source that
    # existed before the Gulf markets were launched.
    country: str = Field(default="PK", min_length=2, max_length=2)

    # For RSS. Must be a URL that has actually been fetched and parsed -- the
    # verification command is what puts one here, never a guess.
    feed_url: str | None = None
    # For HTML and PDF: the listing page to start from.
    page_url: str | None = None

    enabled: bool = False
    credibility: int = Field(default=50, ge=0, le=100)
    fetch_interval_minutes: int = Field(default=60, ge=5, le=1440)
    timeout_seconds: int = Field(default=30, ge=5, le=120)
    max_retries: int = Field(default=2, ge=0, le=5)
    polite_delay_seconds: int = Field(default=3, ge=0, le=60)
    # "unsupported" sources stay in the file with a note explaining what was
    # tried, so nobody has to rediscover that a site has no usable feed.
    notes: str | None = None

    @property
    def tier_rank(self) -> int:
        """Sortable form of the tier. "1" -> 10, "1b" -> 11, "2" -> 20."""
        number = int(self.tier[0])
        letter = self.tier[1:] or "a"
        return number * 10 + (ord(letter) - ord("a"))

    @field_validator("domain")
    @classmethod
    def _domain_has_no_scheme(cls, value: str) -> str:
        if "://" in value or value.startswith("www."):
            raise ValueError(
                f"domain should be a bare hostname like 'brecorder.com', got {value!r}"
            )
        return value.lower()

    @field_validator("feed_url", "page_url")
    @classmethod
    def _urls_are_absolute(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith(("http://", "https://")):
            raise ValueError(f"must be an absolute URL, got {value!r}")
        return value


class SourceFile(BaseModel):
    """The whole of sources.yaml."""

    model_config = ConfigDict(extra="forbid")

    version: int = 1
    sources: list[SourceDef]

    @field_validator("sources")
    @classmethod
    def _slugs_are_unique(cls, value: list[SourceDef]) -> list[SourceDef]:
        seen: set[str] = set()
        for source in value:
            if source.slug in seen:
                raise ValueError(f"duplicate slug: {source.slug}")
            seen.add(source.slug)
        return value

    @field_validator("sources")
    @classmethod
    def _enabled_sources_know_where_to_look(cls, value: list[SourceDef]) -> list[SourceDef]:
        """An enabled source must have somewhere to fetch from.

        This is the check that stops a half-finished entry from silently
        collecting nothing while appearing healthy.
        """
        for source in value:
            if not source.enabled:
                continue
            if source.method == SourceMethod.RSS and not source.feed_url:
                raise ValueError(f"{source.slug}: enabled RSS source has no feed_url")
            if source.method != SourceMethod.RSS and not source.page_url:
                raise ValueError(f"{source.slug}: enabled {source.method} source has no page_url")
        return value


@dataclass(slots=True)
class RawItem:
    """One item as a source type produced it, before any cleaning.

    This is the common currency between the three source types. A new source
    type only has to produce these; everything downstream -- normalising,
    de-duplicating, storing, analysing -- is shared and does not change.
    """

    url: str
    title: str
    published_at: datetime | None = None
    # A short description from the feed, used only as a fallback hint for the
    # analyser. Never shown to a user as if it were our summary.
    summary_hint: str | None = None
    # Full text, when the source type already has it. Usually filled in later
    # by the extractor. Internal use only.
    body: str | None = None
    extra: dict = field(default_factory=dict)


@dataclass(slots=True)
class FetchOutcome:
    """What one attempt at one source produced. Written to source_fetch_log."""

    items: list[RawItem]
    ok: bool
    status: int | None = None
    elapsed_ms: int = 0
    error: str | None = None
    #: A 304: nothing changed since the validators we sent. `ok` is True
    #: and `items` is empty, and neither is a problem.
    not_modified: bool = False
    #: What the server sent with a 200, for the next conditional request.
    etag: str | None = None
    last_modified: str | None = None


@dataclass(frozen=True)
class Validators:
    """What a source answered last time, so the next request can ask
    "has this changed?" rather than "give me this". Kept on the source row
    by the collector and handed to the handler at fetch time, rather than
    put on SourceDef, because they are state and SourceDef is the file."""

    etag: str | None = None
    last_modified: str | None = None


class SourceType(ABC):
    """The interface every kind of source implements.

    Deliberately small. A source type's only job is to turn a SourceDef into a
    list of RawItems; it does not know about the database, de-duplication or
    the language model.
    """

    #: Which `method:` value in sources.yaml this class handles.
    method: SourceMethod

    @abstractmethod
    def fetch(
        self, source: SourceDef, client, validators: Validators | None = None
    ) -> FetchOutcome:
        """Collect what is currently available from this source.

        Must not raise. One source failing has to be a recorded failure, never
        an exception that ends the run for the other hundred.

        `validators` is what the source answered last time; a handler that
        can make a conditional request uses them, and one that cannot
        ignores them.
        """
        raise NotImplementedError

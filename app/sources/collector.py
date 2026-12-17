"""A collection run.

Loads sources.yaml into the database, fetches everything that is due, stores
what is new, and records what happened at every step.

The rule that shapes this file: **one source failing must never end the run.**
Every fetch is wrapped, every failure is written to source_fetch_log, and the
loop carries on. A run that collects 54 sources and records 2 failures is a
good run; a run that collects 12 and raises is a bug.
"""

from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.logging import get_logger
from app.models.content import Article, ArticleCompany, ArticleContent, Story
from app.models.enums import (
    AnalysisStatus,
    ExtractionStatus,
    Language,
    PipelineStage,
    SourceMethod,
    SourceStatus,
    TranslationStatus,
)
from app.models.monitoring import PipelineEvent
from app.models.source import Source, SourceFetchLog
from app.sources import gdelt
from app.sources.handlers import HANDLERS
from app.sources.http import PoliteClient
from app.sources.normalize import (
    canonical_url,
    content_hash,
    looks_like_same_story,
    normalize_company,
    title_key,
    url_hash,
)
from app.sources.schema import RawItem, SourceDef, SourceFile, Validators

log = get_logger("collector")

SOURCES_FILE = Path("config/sources.yaml")

#: "Is this source actually collected right now", as SQL. An admin's switch in
#: the portal beats sources.yaml; null means follow the file. Every query that
#: picks sources to fetch uses this, never Source.enabled on its own.
COLLECTING = func.coalesce(Source.enabled_override, Source.enabled).is_(True)

#: How many consecutive failures before a source is called "failing" rather
#: than just unlucky. One bad night is not a broken source.
FAILURE_THRESHOLD = 3

#: A response slower than this, repeatedly, earns the "slow" status.
SLOW_RESPONSE_MS = 10_000

#: Only consider stories from roughly the same news cycle for clustering. Two
#: identically-worded headlines a month apart are two events, not one.
STORY_WINDOW = dt.timedelta(days=3)


@dataclass
class RunStats:
    """What a run did, for the report and for pipeline_event."""

    run_id: str
    sources_attempted: int = 0
    sources_ok: int = 0
    sources_failed: int = 0
    #: Answered 304: counted in `sources_ok` too, and here on their own, so
    #: the report can say how much of a pass cost the publishers nothing.
    sources_not_modified: int = 0
    items_found: int = 0
    items_new: int = 0
    duplicates_url: int = 0
    duplicates_content: int = 0
    stories_created: int = 0
    stories_joined: int = 0
    errors: list[tuple[str, str]] = field(default_factory=list)


# -- loading the source list -------------------------------------------------


def load_source_file(path: Path = SOURCES_FILE) -> SourceFile:
    """Read and validate sources.yaml. Raises if the file is malformed --
    a bad source list should stop a deploy, not quietly collect nothing."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return SourceFile.model_validate(raw)


def sync_sources(db: Session, path: Path = SOURCES_FILE) -> tuple[int, int]:
    """Make the database match sources.yaml.

    Configuration fields are overwritten from the file; health fields are left
    alone, because they belong to the collector, not to the file. Returns
    (created, updated).
    """
    source_file = load_source_file(path)
    created = updated = 0

    existing = {s.slug: s for s in db.scalars(select(Source)).all()}

    for definition in source_file.sources:
        row = existing.get(definition.slug)
        if row is None:
            row = Source(slug=definition.slug)
            db.add(row)
            created += 1
        else:
            updated += 1

        # A changed address is a different source wearing the same slug. The
        # old one's record -- blocked, failing, last tried an hour ago --
        # says nothing about the new one, and kept, it stopped the new
        # address being tried until the old interval had run out: a feed
        # that replaced a Cloudflare-blocked page sat BLOCKED for three
        # hours after the file said otherwise.
        moved = row.id is not None and (
            row.method != definition.method
            or row.feed_url != definition.feed_url
            or row.page_url != definition.page_url
        )

        row.name = definition.name
        row.domain = definition.domain
        row.tier = definition.tier
        row.tier_rank = definition.tier_rank
        row.category = definition.category
        row.language = definition.language
        row.method = definition.method
        row.feed_url = definition.feed_url
        row.page_url = definition.page_url
        row.country = definition.country.upper()
        if moved:
            row.status = SourceStatus.UNKNOWN
            row.last_attempt_at = None
            row.last_error = None
            row.consecutive_failures = 0
        row.enabled = definition.enabled
        row.credibility = definition.credibility
        row.fetch_interval_minutes = definition.fetch_interval_minutes
        row.timeout_seconds = definition.timeout_seconds
        row.max_retries = definition.max_retries
        row.polite_delay_seconds = definition.polite_delay_seconds
        row.notes = definition.notes
        # A source the file marks as having no feed is unsupported until
        # verification says otherwise.
        if not definition.enabled and row.status == SourceStatus.UNKNOWN:
            row.status = (
                SourceStatus.UNSUPPORTED
                if definition.method == SourceMethod.RSS and not definition.feed_url
                else SourceStatus.UNKNOWN
            )

    db.flush()
    # The search sources are not in the file: they follow the watchlists and
    # the launched markets, and are refreshed here so a company confirmed
    # an hour ago is searched for on the next pass.
    gdelt.sync(db)
    return created, updated


def due_sources(db: Session, now: dt.datetime | None = None) -> list[Source]:
    """The enabled sources whose interval has elapsed."""
    now = now or dt.datetime.now(dt.UTC)
    candidates = db.scalars(select(Source).where(COLLECTING)).all()
    due: list[Source] = []
    for source in candidates:
        if source.last_attempt_at is None:
            due.append(source)
            continue
        elapsed = now - source.last_attempt_at
        if elapsed >= dt.timedelta(minutes=source.fetch_interval_minutes):
            due.append(source)
    # Most credible first: if a run is cut short, we would rather have the
    # State Bank than a tech blog.
    due.sort(key=lambda s: (s.tier_rank, -s.credibility))
    return due


# -- storing what was collected ----------------------------------------------


def publisher_for(db: Session, source: Source, item: RawItem) -> Source:
    """The source an item is stored under.

    Normally the one that fetched it. For a search hit (`publisher_domain`
    in the item's extra) it is the configured source for that domain when
    there is one, so a Dawn story found through GDELT is a Dawn story; a
    domain nobody configured keeps the search source. Only a source that
    is itself a search is ever re-homed, so a feed's own items are never
    moved by this.
    """
    if source.method != SourceMethod.GDELT:
        return source
    domain = ((item.extra or {}).get("publisher_domain") or "").lower().removeprefix("www.")
    if not domain:
        return source
    publisher = db.scalar(
        select(Source).where(
            Source.domain.in_((domain, f"www.{domain}")),
            Source.method != SourceMethod.GDELT,
        ).order_by(Source.tier_rank, Source.credibility.desc()).limit(1)
    )
    return publisher or source


def _assign_story(db: Session, article: Article, now: dt.datetime) -> str:
    """Put an article into a story, creating one if nothing matches.

    Returns "created" or "joined", for the run statistics.
    """
    since = now - STORY_WINDOW
    key = article.title_key

    # Cheap exact-key lookup first, then a similarity pass over recent stories
    # only. Comparing against every story ever written would get slower every
    # day for no benefit.
    recent = db.scalars(
        select(Story).where(Story.last_seen_at >= since).order_by(Story.last_seen_at.desc()).limit(300)
    ).all()

    match = next((s for s in recent if s.title_key == key), None)
    if match is None:
        match = next((s for s in recent if looks_like_same_story(s.title, article.title)), None)

    if match is None:
        story = Story(
            title=article.title,
            title_key=key,
            first_seen_at=now,
            last_seen_at=now,
            article_count=1,
        )
        db.add(story)
        db.flush()
        story.lead_article_id = article.id
        article.story_id = story.id
        return "created"

    article.story_id = match.id
    match.article_count += 1
    match.last_seen_at = now

    # The most credible source leads the story. Compare against the current
    # leader rather than re-reading them all.
    if match.lead_article_id:
        leader = db.get(Article, match.lead_article_id)
        if leader and leader.source and article.source:
            if article.source.credibility > leader.source.credibility:
                match.lead_article_id = article.id
    return "joined"


def store_item(db: Session, source: Source, item: RawItem, stats: RunStats) -> Article | None:
    """Store one collected item, unless we already have it.

    Returns the new Article, or None if it was a duplicate.
    """
    now = dt.datetime.now(dt.UTC)
    canonical = canonical_url(item.url)
    digest = url_hash(item.url)

    if db.scalar(select(Article.id).where(Article.url_hash == digest)) is not None:
        stats.duplicates_url += 1
        return None

    # A search hit is filed under the publisher when the publisher is one
    # of ours: the article then carries that source's tier and credibility
    # and sits beside the copy its own feed would have brought, instead of
    # under the search's low-credibility row. An unknown domain stays with
    # the search source, which is what "low tier" means in practice.
    source = publisher_for(db, source, item)

    body = item.body
    body_hash = content_hash(body) if body else None
    if body_hash and db.scalar(
        select(Article.id).where(Article.content_hash == body_hash)
    ) is not None:
        # Same text, different URL -- a repost or a syndicated copy.
        stats.duplicates_content += 1
        return None

    article = Article(
        source_id=source.id,
        url=item.url,
        url_canonical=canonical,
        url_hash=digest,
        content_hash=body_hash,
        title=item.title[:1000],
        title_key=title_key(item.title),
        published_at=item.published_at,
        fetched_at=now,
        original_language=source.language or Language.ENGLISH,
        translation_status=(
            TranslationStatus.NOT_NEEDED
            if source.language == Language.ENGLISH
            else TranslationStatus.PENDING
        ),
        analysis_status=AnalysisStatus.PENDING,
        # A source that hands over the text with the headline -- a page
        # read in full, a PDF, a PSX filing -- has nothing left to fetch.
        # Left PENDING, the extractor went back for every one of them and
        # fed a scanned PDF to an HTML parser, which logged an error per
        # document and found nothing the item did not already carry.
        body_status=ExtractionStatus.DONE if body else ExtractionStatus.PENDING,
    )
    db.add(article)
    db.flush()

    if body:
        db.add(
            ArticleContent(
                article_id=article.id,
                body=body,
                char_count=len(body),
                extracted_at=now,
            )
        )

    # A stock-exchange announcement is *by* a company, and the handler
    # knows which: the page it was read from is that company's. Linked
    # here so the "you track Interloop" rule and the competitor timeline
    # see it at once, rather than only once a model has read the body and
    # found the name the handler put there. The analyser rewrites this
    # table when it does read the article, from the same text. A GDELT
    # company search names its company the same way (`company_name`).
    extra = item.extra or {}
    company = extra.get("company_name") or ""
    symbol = extra.get("psx_symbol")
    if symbol and not company:
        company = (item.title or "").split(f"({symbol})", 1)[0].strip(" :")
    key = normalize_company(company) if company else ""
    if key:
        db.add(ArticleCompany(article_id=article.id, name=company[:200], normalized_name=key[:200]))

    outcome = _assign_story(db, article, now)
    if outcome == "created":
        stats.stories_created += 1
    else:
        stats.stories_joined += 1

    return article


# -- the run -----------------------------------------------------------------


def collect_source(
    db: Session, source: Source, client: PoliteClient, stats: RunStats
) -> None:
    """Fetch one source and record the outcome. Never raises."""
    started = dt.datetime.now(dt.UTC)
    stats.sources_attempted += 1
    source.last_attempt_at = started

    entry = SourceFetchLog(
        source_id=source.id, run_id=stats.run_id, started_at=started, ok=False
    )
    db.add(entry)

    try:
        handler = HANDLERS.get(source.method)
        if handler is None:
            raise RuntimeError(f"no handler for method {source.method}")

        definition = SourceDef(
            slug=source.slug,
            name=source.name,
            domain=source.domain,
            tier=source.tier,
            category=source.category,
            language=source.language,
            method=source.method,
            feed_url=source.feed_url,
            page_url=source.page_url,
            enabled=source.collecting,
            credibility=source.credibility,
            fetch_interval_minutes=source.fetch_interval_minutes,
            timeout_seconds=source.timeout_seconds,
            max_retries=source.max_retries,
            polite_delay_seconds=source.polite_delay_seconds,
        )
        outcome = handler.fetch(
            definition, client,
            validators=Validators(etag=source.etag, last_modified=source.last_modified),
        )

        entry.finished_at = dt.datetime.now(dt.UTC)
        entry.http_status = outcome.status
        entry.response_ms = outcome.elapsed_ms
        entry.items_found = len(outcome.items)
        entry.ok = outcome.ok
        entry.error = outcome.error
        entry.not_modified = outcome.not_modified

        stats.items_found += len(outcome.items)

        if not outcome.ok:
            _record_failure(source, outcome.error or "fetch failed", outcome.status)
            stats.sources_failed += 1
            stats.errors.append((source.slug, outcome.error or "fetch failed"))
            log.warning(
                "source failed",
                extra={"source": source.slug, "status": outcome.status,
                       "detail": (outcome.error or "")[:160]},
            )
            return

        new_count = 0
        for item in outcome.items:
            # One malformed item must not lose the other forty -- and that
            # includes the forty stored before it. Each item gets a savepoint,
            # so a failure undoes that item alone. This used to call
            # `db.rollback()`, which rolls back the root transaction: every
            # article stored for this source so far, and the fetch-log entry
            # with them, vanished, and the loop carried on counting articles
            # that no longer existed and setting fields on a detached row.
            try:
                with db.begin_nested():
                    if store_item(db, source, item, stats) is not None:
                        new_count += 1
            except Exception as exc:
                log.warning(
                    "item failed to store",
                    extra={"source": source.slug, "url": item.url[:120],
                           "detail": f"{type(exc).__name__}: {exc}"[:160]},
                )

        entry.items_new = new_count
        stats.items_new += new_count
        stats.sources_ok += 1
        if outcome.not_modified:
            stats.sources_not_modified += 1
        _record_success(source, outcome, new_count)

        # A 200 that carried validators replaces the ones we had; a 200
        # without them keeps the old pair, since sending a stale validator
        # costs nothing and the server may simply have omitted them once.
        if outcome.etag:
            source.etag = outcome.etag[:255]
        if outcome.last_modified:
            source.last_modified = outcome.last_modified[:64]

        log.info(
            "source collected",
            extra={"source": source.slug, "found": len(outcome.items), "new": new_count,
                   "ms": outcome.elapsed_ms, "not_modified": outcome.not_modified},
        )

    except Exception as exc:
        detail = f"{type(exc).__name__}: {exc}"[:400]
        entry.finished_at = dt.datetime.now(dt.UTC)
        entry.error = detail
        entry.ok = False
        _record_failure(source, detail, None)
        stats.sources_failed += 1
        stats.errors.append((source.slug, detail))
        log.error("source raised", extra={"source": source.slug, "detail": detail})


def _record_success(source: Source, outcome, new_count: int) -> None:
    now = dt.datetime.now(dt.UTC)
    source.last_success_at = now
    source.last_http_status = outcome.status
    source.last_response_ms = outcome.elapsed_ms
    source.last_error = None
    source.consecutive_failures = 0
    if new_count:
        source.last_new_item_at = now
    source.status = (
        SourceStatus.SLOW if (outcome.elapsed_ms or 0) > SLOW_RESPONSE_MS else SourceStatus.OK
    )


def _record_failure(source: Source, error: str, status: int | None) -> None:
    source.consecutive_failures += 1
    source.last_error = error[:1000]
    source.last_http_status = status
    if status in (401, 403):
        source.status = SourceStatus.BLOCKED
    elif source.consecutive_failures >= FAILURE_THRESHOLD:
        source.status = SourceStatus.FAILING


def run_collection(db: Session, limit: int | None = None) -> RunStats:
    """One full pass over the sources that are due."""
    stats = RunStats(run_id=str(uuid.uuid4()))
    started = dt.datetime.now(dt.UTC)

    sources = due_sources(db)
    # The search sources sort last (tier 6) and are rationed per pass:
    # GDELT asks for one request every five seconds, and a hundred of them
    # would hold the pass for eight minutes. The rest are due next time.
    sources = gdelt.cap_per_pass(sources, get_settings().gdelt_max_queries_per_pass)
    if limit:
        sources = sources[:limit]

    log.info("collection starting", extra={"run_id": stats.run_id, "sources": len(sources)})

    client = PoliteClient()
    try:
        for source in sources:
            collect_source(db, source, client, stats)
            db.commit()
    finally:
        client.close()

    for stage, count in (
        (PipelineStage.COLLECTED, stats.items_found),
        (PipelineStage.DEDUPED, stats.items_new),
    ):
        db.add(
            PipelineEvent(
                run_id=stats.run_id,
                stage=stage,
                count=count,
                occurred_at=dt.datetime.now(dt.UTC),
                detail={
                    "sources_ok": stats.sources_ok,
                    "sources_failed": stats.sources_failed,
                    "sources_not_modified": stats.sources_not_modified,
                    "duplicates_url": stats.duplicates_url,
                    "duplicates_content": stats.duplicates_content,
                },
            )
        )
    db.commit()

    log.info(
        "collection finished",
        extra={
            "run_id": stats.run_id,
            "seconds": int((dt.datetime.now(dt.UTC) - started).total_seconds()),
            "found": stats.items_found,
            "new": stats.items_new,
            "ok": stats.sources_ok,
            "not_modified": stats.sources_not_modified,
            "failed": stats.sources_failed,
        },
    )
    return stats


def silent_sources(db: Session, days: int = 3) -> list[Source]:
    """Sources that fetch successfully but have produced nothing new for a while.

    This is the failure that looks healthy: a feed URL that still returns 200
    and a valid document, but whose contents stopped changing because the
    publisher moved the feed. Worth showing prominently in the admin portal.
    """
    cutoff = dt.datetime.now(dt.UTC) - dt.timedelta(days=days)
    return list(
        db.scalars(
            select(Source)
            .where(
                COLLECTING,
                Source.status == SourceStatus.OK,
                func.coalesce(Source.last_new_item_at, Source.created_at) < cutoff,
            )
            .order_by(Source.tier_rank)
        ).all()
    )

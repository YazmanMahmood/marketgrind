"""Fetching the article behind a headline.

An RSS feed hands over a title, a link and a date. It does not hand over the
article, and the article is where the numbers are. "Petrol up Rs2 to Rs313" is
the headline; "Rs313 per litre with effect from 5 December" is paragraph two.
Until this module existed the pipeline analysed headlines, which produced
correct-looking topics and summaries and *never a single extractable figure* --
the failure that looks exactly like success.

**Why this is a separate pass and not part of collection.** Collection walks
every due source and has to finish promptly; a hundred and fifteen article
fetches, each behind a per-domain delay, would turn a thirty-second pass into
a quarter of an hour and hold up every source behind the slowest publisher.
Separating it also means we only fetch pages for articles that survived
de-duplication *and* the headline filter -- so a cricket report costs us
nothing, where fetching inside the feed handler would have paid for it before
anyone looked at the headline.

**Politeness is the constraint, not the throughput.** Every request goes
through `PoliteClient`, which identifies us, obeys robots.txt and spaces
requests per domain. On top of that this pass is capped twice: a budget for
the whole run, and a smaller one per source, so a prolific newspaper cannot
consume the run and leave the regulators unfetched.

**Nothing here raises.** Every article ends in a state that explains itself:
DONE with text, EMPTY if the page had nothing extractable, DISALLOWED if
robots said no, FAILED if the network did, SKIPPED if we decided not to ask.
An article that ends anywhere but DONE is still analysed -- on its headline,
as before -- because a degraded alert beats no alert.
"""

from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass, field

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.analysis.prefilter import prefilter
from app.logging import get_logger
from app.models.content import Article, ArticleContent
from app.models.enums import AnalysisStatus, ExtractionStatus, PipelineStage
from app.models.monitoring import PipelineEvent
from app.models.source import Source
from app.sources.handlers import extract_article
from app.sources.http import PoliteClient

log = get_logger("extract")

#: Articles per pass. The ceiling on how much of a publisher's bandwidth one
#: run can take, and -- with the worker's interval -- on our whole footprint.
#: Sixty every five minutes is roughly one request every five seconds spread
#: across fifteen domains, which is slower than a single person reading.
DEFAULT_BUDGET = 60

#: Articles per source per pass. Without it, one newspaper publishing forty
#: stories in an hour takes the entire budget and the regulators -- the
#: sources whose figures the estimator actually needs -- wait for the next run.
PER_SOURCE_BUDGET = 8

#: How many times a network failure is retried before we stop asking. A page
#: that has failed twice is not usually coming back, and the article is still
#: analysed on its headline.
MAX_ATTEMPTS = 2

#: How far back the pass looks for an article that has *already been
#: analysed*. One of those is stale news by now; re-fetching it would spend
#: today's budget on yesterday, and the only thing the body could still feed
#: is the competitor reader.
#:
#: An article analysis is still waiting for is a different matter, and the
#: window does not apply to it. `pending_articles` holds an article back until
#: its body is settled, so one that slipped past this window unfetched -- the
#: worker was down for a day, or extraction itself was broken -- was never
#: analysed, never matched, and never would have been: the two queues each
#: waited for the other for ever. The run budget and the attempt cap are what
#: bound the work; the window is only about not re-fetching old news.
EXTRACT_WINDOW = dt.timedelta(days=1)

#: Below this many characters, what came back is a cookie banner, a paywall
#: stub or a navigation menu rather than an article. Storing it would be
#: worse than storing nothing: analysis would treat it as the article.
MIN_BODY_CHARS = 350


@dataclass
class ExtractStats:
    run_id: str = ""
    considered: int = 0
    fetched: int = 0
    stored: int = 0
    empty: int = 0
    failed: int = 0
    disallowed: int = 0
    skipped: int = 0
    by_source: dict[str, int] = field(default_factory=dict)

    def summary_line(self) -> str:
        return (
            f"considered {self.considered}, fetched {self.fetched}, "
            f"stored {self.stored}, empty {self.empty}, failed {self.failed}, "
            f"disallowed {self.disallowed}, skipped {self.skipped}"
        )


def needs_body(db: Session, limit: int = DEFAULT_BUDGET * 4) -> list[Article]:
    """Articles whose text we do not have yet, most credible source first.

    The same ordering as the analysis queue, and for the same reason: when a
    pass is cut short, the budget should have gone on the State Bank rather
    than on a tech blog.

    Asks for more rows than the budget because the per-source cap and the
    headline filter will both thin the list, and a query that returned exactly
    the budget would under-fill the run every time one source dominated it.
    """
    cutoff = dt.datetime.now(dt.UTC) - EXTRACT_WINDOW
    return list(
        db.scalars(
            select(Article)
            .join(Source, Article.source_id == Source.id)
            .where(
                Article.body_status.in_(
                    [ExtractionStatus.PENDING, ExtractionStatus.FAILED]
                ),
                Article.body_attempts < MAX_ATTEMPTS,
                # Whatever its age, if analysis is waiting on it. See the
                # note on EXTRACT_WINDOW for the deadlock this avoids.
                or_(
                    Article.analysis_status == AnalysisStatus.PENDING,
                    Article.fetched_at >= cutoff,
                ),
            )
            .order_by(Source.tier_rank, Source.credibility.desc(), Article.fetched_at)
            .limit(limit)
        )
    )


def _settle(
    article: Article,
    status: ExtractionStatus,
    stats: ExtractStats,
    error: str | None = None,
) -> None:
    article.body_status = status
    article.body_error = error[:200] if error else None


def extract_one(
    db: Session, article: Article, client: PoliteClient, stats: ExtractStats
) -> ExtractionStatus:
    """Fetch and store one article's text. Never raises.

    Returns the status the article ended in, which is also written to the row.
    """
    stats.considered += 1
    source = article.source

    # The same judgement analysis will make later, on the headline alone.
    #
    # I briefly weakened this to "drop only sport and showbiz", on the
    # reasoning that the body is what rescues a bland headline and we cannot
    # rescue what we never fetch. The data said otherwise: The News
    # International's feed is domestic politics, and the weaker test fetched
    # twenty-three articles about election deadlocks that could never produce
    # a business figure. The headline test was right; its vocabulary was the
    # problem, and `SIGNALS_EN` now covers the commodities the industry table
    # depends on.
    verdict = prefilter(article.title, None, source.tier if source else None)
    if not verdict.keep:
        stats.skipped += 1
        _settle(article, ExtractionStatus.SKIPPED, stats, f"headline filter: {verdict.reason}")
        return ExtractionStatus.SKIPPED

    article.body_attempts += 1
    page = client.get(
        article.url,
        timeout=source.timeout_seconds if source else 30,
        max_retries=0,  # the pass runs again in five minutes; that is the retry
        delay=source.polite_delay_seconds if source else 3,
    )
    stats.fetched += 1

    if page.disallowed:
        stats.disallowed += 1
        # Not a failure and never retried: nothing is broken and the publisher
        # has told us the answer.
        _settle(article, ExtractionStatus.DISALLOWED, stats, "robots.txt disallows this page")
        return ExtractionStatus.DISALLOWED

    if not page.ok or not page.content:
        stats.failed += 1
        _settle(
            article,
            ExtractionStatus.FAILED,
            stats,
            f"HTTP {page.status}: {page.error}" if page.status else (page.error or "fetch failed"),
        )
        return ExtractionStatus.FAILED

    try:
        _, body, _ = extract_article(page.text, article.url)
    except Exception as exc:  # a malformed page is not a reason to stop the pass
        stats.failed += 1
        _settle(article, ExtractionStatus.FAILED, stats, f"{type(exc).__name__}: {exc}")
        return ExtractionStatus.FAILED

    if not body or len(body) < MIN_BODY_CHARS:
        stats.empty += 1
        # Never retried. A paywall is not a transient condition, and a page
        # that renders its text in JavaScript will render it in JavaScript
        # again in five minutes.
        _settle(
            article,
            ExtractionStatus.EMPTY,
            stats,
            f"only {len(body) if body else 0} characters extracted",
        )
        return ExtractionStatus.EMPTY

    now = dt.datetime.now(dt.UTC)
    content = db.get(ArticleContent, article.id)
    if content is None:
        db.add(
            ArticleContent(
                article_id=article.id, body=body, char_count=len(body), extracted_at=now
            )
        )
    else:
        content.body = body
        content.char_count = len(body)
        content.extracted_at = now

    _settle(article, ExtractionStatus.DONE, stats)
    stats.stored += 1
    if source:
        stats.by_source[source.slug] = stats.by_source.get(source.slug, 0) + 1
    return ExtractionStatus.DONE


def run_extraction(db: Session, budget: int = DEFAULT_BUDGET) -> ExtractStats:
    """One pass: fetch the text behind as many headlines as the budget allows."""
    stats = ExtractStats(run_id=str(uuid.uuid4()))
    started = dt.datetime.now(dt.UTC)

    candidates = needs_body(db)
    if not candidates:
        log.info("nothing to extract")
        return stats

    client = PoliteClient()
    per_source: dict[int, int] = {}
    spent = 0
    try:
        for article in candidates:
            if spent >= budget:
                break
            # The per-source cap is counted against *fetches*, not successes,
            # so a source serving errors cannot burn the run on retries.
            used = per_source.get(article.source_id, 0)
            if used >= PER_SOURCE_BUDGET:
                continue

            before = stats.fetched
            extract_one(db, article, client, stats)
            if stats.fetched > before:
                per_source[article.source_id] = used + 1
                spent += 1
            db.commit()
    finally:
        client.close()

    db.add(
        PipelineEvent(
            run_id=stats.run_id,
            stage=PipelineStage.EXTRACTED,
            count=stats.stored,
            occurred_at=dt.datetime.now(dt.UTC),
            detail={
                "considered": stats.considered,
                "fetched": stats.fetched,
                "empty": stats.empty,
                "failed": stats.failed,
                "disallowed": stats.disallowed,
                "skipped": stats.skipped,
                "by_source": stats.by_source,
            },
        )
    )
    db.commit()

    log.info(
        "extraction finished",
        extra={
            "run_id": stats.run_id,
            "seconds": int((dt.datetime.now(dt.UTC) - started).total_seconds()),
            "result": stats.summary_line(),
        },
    )
    return stats


def coverage(db: Session, days: int = 7) -> dict[str, int]:
    """How many recent articles we actually have the text of.

    The number that matters for the whole product: an article without a body
    can be summarised but can never produce a figure, so this is the ceiling
    on how much of the Business Impact Estimator can ever fire.
    """
    from sqlalchemy import func

    cutoff = dt.datetime.now(dt.UTC) - dt.timedelta(days=days)
    rows = db.execute(
        select(Article.body_status, func.count(Article.id))
        .where(Article.fetched_at >= cutoff)
        .group_by(Article.body_status)
    ).all()
    return {str(getattr(status, "value", status)): count for status, count in rows}

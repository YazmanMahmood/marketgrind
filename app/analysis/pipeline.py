"""One pass of analysis over the articles waiting for it.

The shape of this file is the same as the collector's, and for the same
reason: **one bad article must never end the run.** Every article is handled
inside a try, every outcome is written down, and the loop carries on. A pass
that analyses forty-eight articles and records two failures is a good pass.

The order is fixed and each step can stop the article going further:

    detect language -> pre-filter -> translate -> analyse -> verify -> store

The pre-filter comes before translation on purpose. Translating a film review
into English and only then deciding it is a film review means paying for the
call we were trying to avoid.
"""

from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis import llm
from app.analysis.groq_client import GroqClient, GroqNotConfigured, get_client
from app.analysis.language import detect_language, needs_translation
from app.analysis.prefilter import prefilter
from app.analysis.prompts import build_system_prompt, build_user_prompt
from app.analysis.schema import ArticleAnalysis, parse_analysis
from app.analysis.translate import translate
from app.analysis.verify import verify_facts
from app.logging import get_logger
from app.models.content import (
    Article,
    ArticleCity,
    ArticleCompany,
    ArticleContent,
    ArticleIndustry,
    ExtractedFact,
)
from app.models.enums import (
    AnalysisStatus,
    ExtractionStatus,
    Language,
    LlmPurpose,
    PipelineStage,
    TranslationStatus,
)
from app.models.monitoring import PipelineEvent
from app.sources.normalize import normalize_company

log = get_logger("analysis")

#: How many times an article is retried before it is left alone. Three passes
#: is enough to ride out a rate-limit spell or a Groq outage; beyond that the
#: article is probably the problem and retrying it forever would quietly eat
#: the quota every other article needs.
MAX_ANALYSIS_ATTEMPTS = 3

#: How many articles in a row every provider may refuse for rate before the
#: pass gives up. Each refusal already waited out the clients' own retries.
STOP_AFTER_REFUSALS = 2

#: Articles per pass. The worker runs every few minutes, so this is a ceiling
#: on how much of Groq's rate limit one pass can consume, not a limit on
#: throughput.
DEFAULT_BATCH_SIZE = 40


@dataclass
class AnalysisStats:
    """What a pass did. Written to pipeline_event and printed by the CLI."""

    run_id: str
    considered: int = 0
    prefiltered_out: int = 0
    translated: int = 0
    translation_failed: int = 0
    analysed: int = 0
    failed: int = 0
    #: Refused by every provider for rate or quota. Not a failure of the
    #: article, so not counted against it: it stays pending, untouched.
    refused: int = 0
    relevant: int = 0
    facts_stored: int = 0
    facts_rejected: int = 0
    fields_rejected: int = 0
    errors: list[tuple[str, str]] = field(default_factory=list)

    def summary_line(self) -> str:
        return (
            f"considered {self.considered}, "
            f"pre-filtered out {self.prefiltered_out}, "
            f"translated {self.translated}, "
            f"analysed {self.analysed}, "
            f"relevant {self.relevant}, "
            f"failed {self.failed}, "
            f"refused for quota {self.refused}, "
            f"facts kept {self.facts_stored} / rejected {self.facts_rejected}"
        )


# -- picking work ------------------------------------------------------------


def pending_articles(db: Session, limit: int = DEFAULT_BATCH_SIZE) -> list[Article]:
    """Articles waiting for analysis, most credible source first.

    Credibility order matters when a pass is cut short by a rate limit: we
    would rather have spent the quota on the State Bank than on a tech blog.
    Within that, oldest first, so nothing is starved.

    Articles whose body is still being fetched are held back. Analysing one
    early would spend a Groq call on a headline and then mark the article
    done, so the text would arrive minutes later with nothing left to do --
    which is precisely the state the whole system was in before extraction
    existed. An article the extractor has *given up* on is not held back: it
    is analysed on its headline, because a thinner alert beats none.
    """
    from app.models.source import Source

    return list(
        db.scalars(
            select(Article)
            .join(Source, Article.source_id == Source.id)
            .where(
                Article.analysis_status == AnalysisStatus.PENDING,
                Article.analysis_attempts < MAX_ANALYSIS_ATTEMPTS,
                Article.body_status != ExtractionStatus.PENDING,
            )
            .order_by(Source.tier_rank, Source.credibility.desc(), Article.fetched_at)
            .limit(limit)
        )
    )


def _body_of(db: Session, article: Article) -> ArticleContent | None:
    return db.get(ArticleContent, article.id)


# -- one article -------------------------------------------------------------


def analyse_article(
    db: Session,
    article: Article,
    client: GroqClient,
    stats: AnalysisStats,
) -> None:
    """Take one article from pending to done, skipped or failed.

    Never raises. Every exit path leaves the article in a state that explains
    itself on the admin page.
    """
    stats.considered += 1
    content = _body_of(db, article)
    body = content.body if content else None
    source = article.source

    # -- language ------------------------------------------------------------
    sample = f"{article.title}\n{(body or '')[:2000]}"
    language = detect_language(sample, declared=source.language if source else None)
    article.original_language = language

    # -- pre-filter ----------------------------------------------------------
    verdict = prefilter(article.title, body, tier=source.tier if source else None)
    if not verdict.keep:
        article.analysis_status = AnalysisStatus.SKIPPED
        article.prefilter_reason = verdict.reason[:120]
        article.relevant = False
        article.analysed_at = dt.datetime.now(dt.UTC)
        stats.prefiltered_out += 1
        log.debug(
            "pre-filtered out",
            extra={"article_id": article.id, "reason": verdict.reason},
        )
        return

    article.prefilter_reason = None

    # -- translation ---------------------------------------------------------
    translated_body: str | None = None
    if needs_translation(language):
        article.translation_status = TranslationStatus.PENDING
        translation = translate(client, article.title, body)
        db.add(translation.llm.to_log(article.id))
        db.add(
            translation.to_log(
                article_id=article.id,
                from_language=language,
                original_title=article.title,
                original_body=body,
            )
        )

        if not translation.ok and translation.llm.rate_limited:
            # Refused for quota, not for content. The article is exactly as
            # translatable as it was, and the next pass with an allowance
            # should see it. Counting this as an attempt wrote off every
            # article that arrived during two days of exhausted keys.
            stats.refused += 1
            stats.errors.append((str(article.id), translation.error or "rate limited"))
            return

        if not translation.ok:
            article.translation_status = TranslationStatus.FAILED
            article.analysis_attempts += 1
            # Left PENDING while attempts remain: a translation failure is
            # usually a rate limit, and the next pass should try again rather
            # than write the article off. But the attempts have to count the
            # same way they do for analysis below. They were incremented and
            # never acted on, so an Urdu article the model could not translate
            # sat PENDING at three attempts for ever -- excluded from every
            # queue by the cap, and from the admin's failed list by its status.
            if article.analysis_attempts >= MAX_ANALYSIS_ATTEMPTS:
                article.analysis_status = AnalysisStatus.FAILED
            stats.translation_failed += 1
            stats.errors.append((str(article.id), translation.error or "translation failed"))
            return

        article.translation_status = TranslationStatus.DONE
        article.title_translated = translation.title
        translated_body = translation.body
        if content is not None and translated_body:
            content.body_translated = translated_body
        stats.translated += 1
    elif language == Language.ENGLISH:
        article.translation_status = TranslationStatus.NOT_NEEDED

    # -- analysis ------------------------------------------------------------
    # The model always reads English where we have it, and the facts are later
    # verified against the same text it read.
    title_for_model = article.title_translated or article.title
    body_for_model = translated_body or body

    from app import countries

    # Judged against the market the source reports on, not Pakistan by
    # default: a Saudi Gazette story about the repo rate concerns Saudi
    # Arabia, and the figures in it are riyals.
    system_prompt = build_system_prompt(countries.by_code(source.country if source else None))
    user_prompt = build_user_prompt(
        title=title_for_model,
        body=body_for_model,
        source_name=source.name if source else "unknown source",
        published=article.published_at.date().isoformat() if article.published_at else None,
    )
    result = client.complete(system=system_prompt, user=user_prompt, purpose=LlmPurpose.ANALYSIS)
    # Groq's free tier refuses two calls in three on a full pass. The same
    # question goes to Gemini when it does; see `llm.rescue_rate_limited`.
    result = llm.rescue_rate_limited(result, system_prompt, user_prompt, LlmPurpose.ANALYSIS)
    db.add_all(result.log_rows(article.id))

    if not result.ok and result.rate_limited:
        # Every provider refused for rate. Nothing about the article was
        # judged, so nothing is recorded against it: it stays pending for a
        # pass that has an allowance. See `run_analysis` for what a run of
        # these does to the pass itself.
        stats.refused += 1
        stats.errors.append((str(article.id), result.error or "rate limited"))
        return

    if not result.ok or result.data is None:
        article.analysis_attempts += 1
        if article.analysis_attempts >= MAX_ANALYSIS_ATTEMPTS:
            article.analysis_status = AnalysisStatus.FAILED
        stats.failed += 1
        stats.errors.append((str(article.id), result.error or "analysis returned nothing"))
        return

    try:
        analysis = parse_analysis(result.data)
    except Exception as exc:
        article.analysis_attempts += 1
        if article.analysis_attempts >= MAX_ANALYSIS_ATTEMPTS:
            article.analysis_status = AnalysisStatus.FAILED
        stats.failed += 1
        stats.errors.append((str(article.id), f"unusable analysis: {type(exc).__name__}: {exc}"))
        log.warning(
            "analysis did not fit the schema",
            extra={"article_id": article.id, "detail": str(exc)[:300]},
        )
        return

    _apply(db, article, analysis, title_for_model, body_for_model, translated_body, stats)
    stats.analysed += 1
    if article.relevant:
        stats.relevant += 1


def _apply(
    db: Session,
    article: Article,
    analysis: ArticleAnalysis,
    title_seen: str,
    body_seen: str | None,
    translated_body: str | None,
    stats: AnalysisStats,
) -> None:
    """Write an accepted analysis onto the article.

    Entity and fact rows are replaced wholesale rather than merged. A re-run
    is meant to supersede what the previous attempt thought, and merging would
    leave the leftovers of an analysis we have decided to discard.
    """
    from app import countries

    # The market the source reports on sets the currency of its figures.
    source = article.source
    article.relevant = bool(analysis.relevant)
    article.pakistan_relevant = bool(analysis.pakistan_relevant)
    article.topic = analysis.topic
    article.category = analysis.category
    article.event_type = analysis.event_type
    article.urgency = analysis.urgency
    article.sentiment = analysis.sentiment
    article.summary = analysis.summary
    article.analysis_status = AnalysisStatus.DONE
    article.analysed_at = dt.datetime.now(dt.UTC)

    _replace(db, ArticleCompany, article.id)
    _replace(db, ArticleCity, article.id)
    _replace(db, ArticleIndustry, article.id)
    _replace(db, ExtractedFact, article.id)

    seen_companies: set[str] = set()
    for name in analysis.companies:
        normalised = normalize_company(name)
        if not normalised or normalised in seen_companies:
            continue
        seen_companies.add(normalised)
        db.add(
            ArticleCompany(article_id=article.id, name=name[:200], normalized_name=normalised[:200])
        )

    seen_cities: set[str] = set()
    for city in analysis.cities:
        key = city.city.strip().lower()
        if not key or key in seen_cities:
            continue
        seen_cities.add(key)
        db.add(ArticleCity(article_id=article.id, city=city.city[:120], province=city.province))

    seen_industries: set[str] = set()
    for industry in analysis.industries:
        key = industry.strip().lower()[:80]
        if not key or key in seen_industries:
            continue
        seen_industries.add(key)
        db.add(ArticleIndustry(article_id=article.id, industry=key))

    # -- the numbers, checked against the article before they are stored -----
    report = verify_facts(
        analysis.facts,
        title=title_seen,
        body=body_seen,
        translated_body=translated_body,
    )
    stats.facts_rejected += report.dropped_facts
    stats.fields_rejected += len(report.dropped_fields)

    if report.anything_dropped:
        log.info(
            "figures rejected: not found in the article",
            extra={
                "article_id": article.id,
                "facts_dropped": report.dropped_facts,
                "fields_dropped": ", ".join(report.dropped_fields[:5]),
                "reasons": "; ".join(dict.fromkeys(report.reasons))[:200],
            },
        )

    from app.analysis import rules

    for fact in report.facts:
        # The sentence decides what the figure is for: phutti filed under
        # cotton is the one case that has bitten so far.
        commodity = rules.settle_commodity(fact.commodity, fact.evidence)
        # Verification checks the figure is in the text; this checks it is
        # the price. A refinery margin of Rs55 per litre is in the text.
        if not rules.plausible(commodity, fact.unit, fact.new_value):
            stats.facts_rejected += 1
            log.info(
                "figure rejected: not a plausible price",
                extra={"article_id": article.id, "commodity": commodity,
                       "unit": fact.unit, "value": fact.new_value},
            )
            continue
        db.add(
            ExtractedFact(
                article_id=article.id,
                commodity=commodity,
                direction=fact.direction,
                magnitude=fact.magnitude,
                unit=fact.unit,
                previous_value=fact.previous_value,
                new_value=fact.new_value,
                effective_date=fact.effective_date,
                evidence=fact.evidence,
                # The market the article reports on is the currency the
                # price is in: a riyal figure from a Saudi source is not
                # "Rs" because the reader is in Lahore.
                currency=countries.currency_for(source.country if source else None),
            )
        )
        stats.facts_stored += 1

    # Then the rules, whose reading of a formulaic figure replaces the
    # model's for that commodity (see app/analysis/rules.py).
    db.flush()
    rules.apply(db, article, f"{title_seen}. {translated_body or body_seen or ''}")


def _replace(db: Session, model: type, article_id: int) -> None:
    """Clear a child table for one article before writing it again."""
    from sqlalchemy import delete

    db.execute(delete(model).where(model.article_id == article_id))


# -- the pass ----------------------------------------------------------------


def run_analysis(
    db: Session,
    limit: int = DEFAULT_BATCH_SIZE,
    client: GroqClient | None = None,
) -> AnalysisStats:
    """Analyse one batch of pending articles.

    Commits after each article rather than at the end. A pass that is
    interrupted halfway -- a container restart, a rate limit that will not
    clear -- should keep the work it has already paid Groq for.
    """
    stats = AnalysisStats(run_id=str(uuid.uuid4()))
    client = client or get_client()

    if not client.configured:
        raise GroqNotConfigured(
            "GROQ_API_KEY is not set, so no articles can be analysed. "
            "Add it to .env and restart the worker."
        )

    articles = pending_articles(db, limit)
    if not articles:
        log.info("nothing to analyse")
        return stats

    log.info("analysis pass starting", extra={"run_id": stats.run_id, "articles": len(articles)})

    refused_in_a_row = 0
    for article in articles:
        refused_before = stats.refused
        try:
            analyse_article(db, article, client, stats)
            db.commit()
        except GroqNotConfigured:
            db.rollback()
            raise
        except Exception as exc:
            db.rollback()
            stats.failed += 1
            stats.errors.append((str(article.id), f"{type(exc).__name__}: {exc}"[:300]))
            log.error(
                "article analysis raised",
                extra={"article_id": article.id, "detail": f"{type(exc).__name__}: {exc}"[:300]},
            )
            # Record the failed attempt in its own transaction, so a broken
            # article cannot be picked up again on every single pass forever.
            try:
                fresh = db.get(Article, article.id)
                if fresh is not None:
                    fresh.analysis_attempts += 1
                    if fresh.analysis_attempts >= MAX_ANALYSIS_ATTEMPTS:
                        fresh.analysis_status = AnalysisStatus.FAILED
                    db.commit()
            except Exception:
                db.rollback()

        # Each refusal has already waited out the clients' retries, about
        # half a minute. Two in a row means the day's allowance is gone on
        # every provider, and forty more articles would spend twenty
        # minutes being told so -- long enough that the next scheduled
        # pass is skipped for this one still running. Stop; the articles
        # are untouched and the next pass picks them up.
        refused_in_a_row = refused_in_a_row + 1 if stats.refused > refused_before else 0
        if refused_in_a_row >= STOP_AFTER_REFUSALS:
            log.warning(
                "every provider is out of quota; stopping the pass",
                extra={"run_id": stats.run_id, "left": len(articles) - stats.considered},
            )
            break

    _record_events(db, stats)
    db.commit()

    log.info("analysis pass finished", extra={"run_id": stats.run_id, "result": stats.summary_line()})
    return stats


def _record_events(db: Session, stats: AnalysisStats) -> None:
    """Write the pass's counts to pipeline_event.

    These rows are the only thing the admin pipeline monitor reads. Nothing on
    that page is computed from a sample or an estimate.
    """
    now = dt.datetime.now(dt.UTC)
    counts = [
        (PipelineStage.PREFILTERED_OUT, stats.prefiltered_out),
        (PipelineStage.ANALYSED, stats.analysed),
        (PipelineStage.ANALYSIS_FAILED, stats.failed),
        (PipelineStage.RELEVANT, stats.relevant),
    ]
    for stage, count in counts:
        db.add(
            PipelineEvent(
                run_id=stats.run_id,
                stage=stage,
                count=count,
                occurred_at=now,
                detail={
                    "considered": stats.considered,
                    "translated": stats.translated,
                    "translation_failed": stats.translation_failed,
                    "facts_stored": stats.facts_stored,
                    "facts_rejected": stats.facts_rejected,
                    "fields_rejected": stats.fields_rejected,
                },
            )
        )

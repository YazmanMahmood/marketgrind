"""Tests for the analysis pass's bookkeeping.

The model is never called. `analyse_article` is driven with the language
detector, the pre-filter and the translator replaced by scripts, because what
is under test is what the pass writes on the article afterwards -- the status
and the attempt count that decide whether it is ever looked at again.
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.analysis import pipeline
from app.analysis.groq_client import LlmResult
from app.analysis.pipeline import MAX_ANALYSIS_ATTEMPTS, AnalysisStats, analyse_article
from app.analysis.prefilter import PrefilterResult
from app.analysis.translate import TranslationResult
from app.models.content import Article
from app.models.enums import (
    AnalysisStatus,
    Category,
    ExtractionStatus,
    Language,
    LlmPurpose,
    SourceMethod,
    SourceStatus,
    TranslationStatus,
)
from app.models.source import Source

NOW = dt.datetime.now(dt.UTC)


def make_article(attempts: int) -> Article:
    source = Source(
        id=1, slug="jang-com-pk", name="Jang", domain="jang.com.pk", tier="2",
        tier_rank=20, category=Category.ECONOMY, language=Language.URDU,
        method=SourceMethod.RSS, enabled=True, credibility=70,
        fetch_interval_minutes=30, timeout_seconds=30, max_retries=2,
        polite_delay_seconds=3, status=SourceStatus.OK, consecutive_failures=0,
    )
    article = Article(
        id=1, source_id=1, url="https://jang.com.pk/news/1",
        url_canonical="https://jang.com.pk/news/1", url_hash="h1",
        title="حکومت کا پیٹرولیم مصنوعات کی نئی قیمتوں کا اعلان", title_key="k",
        published_at=NOW, fetched_at=NOW, original_language=Language.URDU,
        translation_status=TranslationStatus.PENDING,
        analysis_status=AnalysisStatus.PENDING, analysis_attempts=attempts,
        body_status=ExtractionStatus.EMPTY, body_attempts=1,
    )
    article.source = source
    return article


class StubDb:
    def get(self, model, key):
        return None

    def add(self, row) -> None:
        return None


@pytest.fixture
def translation_fails(monkeypatch) -> None:
    failed = TranslationResult(
        ok=False, title=None, body=None, error="rate limited",
        llm=LlmResult(purpose=LlmPurpose.TRANSLATION, model="test", started_at=NOW),
    )
    monkeypatch.setattr(pipeline, "detect_language", lambda sample, declared=None: Language.URDU)
    monkeypatch.setattr(
        pipeline, "prefilter", lambda title, body, tier=None: PrefilterResult(keep=True, reason="")
    )
    monkeypatch.setattr(pipeline, "translate", lambda client, title, body: failed)


def test_a_translation_failure_leaves_the_article_for_the_next_pass(translation_fails) -> None:
    """Usually a rate limit, and the next pass should try again."""
    article = make_article(attempts=0)
    analyse_article(StubDb(), article, client=object(), stats=AnalysisStats(run_id="t"))

    assert article.analysis_status == AnalysisStatus.PENDING
    assert article.analysis_attempts == 1
    assert article.translation_status == TranslationStatus.FAILED


def test_a_translation_that_keeps_failing_ends_the_article_failed(translation_fails) -> None:
    """The attempts were counted and never acted on. An Urdu article the
    model could not translate three times sat PENDING at three attempts for
    ever: the cap kept it out of every queue, and its status kept it out of
    the admin's failed list, so nobody could see it was stuck."""
    article = make_article(attempts=MAX_ANALYSIS_ATTEMPTS - 1)
    stats = AnalysisStats(run_id="t")
    analyse_article(StubDb(), article, client=object(), stats=stats)

    assert article.analysis_attempts == MAX_ANALYSIS_ATTEMPTS
    assert article.analysis_status == AnalysisStatus.FAILED
    assert stats.translation_failed == 1


# -- refused for quota, not for content --------------------------------------


@pytest.fixture
def translation_refused(monkeypatch) -> None:
    refused = TranslationResult(
        ok=False, title=None, body=None, error="rate limited: tokens per day",
        llm=LlmResult(
            purpose=LlmPurpose.TRANSLATION, model="test", started_at=NOW, rate_limited=True
        ),
    )
    monkeypatch.setattr(pipeline, "detect_language", lambda sample, declared=None: Language.URDU)
    monkeypatch.setattr(
        pipeline, "prefilter", lambda title, body, tier=None: PrefilterResult(keep=True, reason="")
    )
    monkeypatch.setattr(pipeline, "translate", lambda client, title, body: refused)


def test_a_translation_refused_for_rate_counts_against_nobody(translation_refused) -> None:
    """Every provider out of quota is not a fact about the article. It was
    counted as one, and three days of exhausted keys wrote off a hundred
    and fifty articles that had never been read."""
    article = make_article(attempts=MAX_ANALYSIS_ATTEMPTS - 1)
    stats = AnalysisStats(run_id="t")
    analyse_article(StubDb(), article, client=object(), stats=stats)

    assert article.analysis_status == AnalysisStatus.PENDING
    assert article.analysis_attempts == MAX_ANALYSIS_ATTEMPTS - 1
    assert stats.refused == 1
    assert stats.translation_failed == 0


class RefusingClient:
    """Groq with its day's tokens spent."""

    configured = True

    def complete(self, system, user, purpose, **kwargs) -> LlmResult:
        return LlmResult(
            purpose=purpose, model="test", started_at=NOW, ok=False,
            rate_limited=True, http_status=429, error="rate limited: tokens per day",
        )


class LoggingStubDb(StubDb):
    def add_all(self, rows) -> None:
        return None


def test_an_analysis_refused_for_rate_counts_against_nobody(monkeypatch) -> None:
    monkeypatch.setattr(pipeline, "detect_language", lambda sample, declared=None: Language.ENGLISH)
    monkeypatch.setattr(
        pipeline, "prefilter", lambda title, body, tier=None: PrefilterResult(keep=True, reason="")
    )
    # Gemini is not asked: what is under test is the bookkeeping after both
    # providers have refused, and a refusal is a refusal whoever gave it.
    monkeypatch.setattr(pipeline.llm, "rescue_rate_limited", lambda result, *a, **k: result)

    article = make_article(attempts=MAX_ANALYSIS_ATTEMPTS - 1)
    stats = AnalysisStats(run_id="t")
    analyse_article(LoggingStubDb(), article, client=RefusingClient(), stats=stats)

    assert article.analysis_status == AnalysisStatus.PENDING
    assert article.analysis_attempts == MAX_ANALYSIS_ATTEMPTS - 1
    assert stats.refused == 1
    assert stats.failed == 0


def test_a_pass_stops_once_every_provider_is_out_of_quota(monkeypatch) -> None:
    """Each refusal has already waited out the client's retries. Forty of
    them is twenty minutes of being told no, long enough that the next
    scheduled pass is skipped because this one is still running."""
    articles = [make_article(attempts=0) for _ in range(6)]
    for index, article in enumerate(articles, start=1):
        article.id = index

    def refuse(db, article, client, stats) -> None:
        stats.considered += 1
        stats.refused += 1

    class Db(StubDb):
        def commit(self) -> None:
            return None

        def rollback(self) -> None:
            return None

    monkeypatch.setattr(pipeline, "pending_articles", lambda db, limit: articles)
    monkeypatch.setattr(pipeline, "analyse_article", refuse)
    monkeypatch.setattr(pipeline, "_record_events", lambda db, stats: None)

    stats = pipeline.run_analysis(Db(), client=RefusingClient())

    assert stats.considered == pipeline.STOP_AFTER_REFUSALS
    assert stats.refused == pipeline.STOP_AFTER_REFUSALS
    assert all(article.analysis_attempts == 0 for article in articles)

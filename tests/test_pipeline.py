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

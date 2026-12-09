"""Tests for fetching the article behind a headline.

The bug this module exists to fix was invisible for three phases: an RSS feed
gives a link, not an article, so `article_content` was empty for every source
and the model read headlines. Summaries still came back. Topics were still
right. Not one figure was ever extracted, because figures live in the body.

So the tests that matter here are not "does it fetch". They are about the two
things that make fetching a hundred and fifteen pages a run acceptable at all:
**the budget holds** and **robots.txt is obeyed** -- and about the states an
article can end in, because an article that ends anywhere but DONE still has
to be analysable on its headline rather than stuck.

No network and no database. The client is a stub that answers from a script,
which is the only way to test a budget: a real client would either need a
publisher to be rude to, or a hundred and fifteen real requests per run.
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.models.content import Article, ArticleContent
from app.models.enums import (
    AnalysisStatus,
    Category,
    ExtractionStatus,
    Language,
    SourceMethod,
    SourceStatus,
    TranslationStatus,
)
from app.models.source import Source
from app.sources import extract
from app.sources.extract import ExtractStats, extract_one, run_extraction
from app.sources.http import FetchResult

NOW = dt.datetime.now(dt.UTC)

#: Long enough to clear MIN_BODY_CHARS, and shaped like an article.
REAL_BODY = (
    "The government increased the price of petrol by Rs2 to Rs313 per litre "
    "with effect from 5 December 2026, while cutting high speed diesel by Re1 "
    "to Rs341 per litre. The revision was notified by the Finance Division "
    "late on Sunday evening and applies for the fortnight. Transporters said "
    "freight rates would be reviewed at the end of the week. The Oil and Gas "
    "Regulatory Authority had recommended a larger increase, which the "
    "government declined to pass on in full. "
) * 2

PAGE = f"<html><body><article><p>{REAL_BODY}</p></article></body></html>"


def make_source(**overrides) -> Source:
    defaults = dict(
        id=1, slug="brecorder-com", name="Business Recorder", domain="brecorder.com",
        tier="2", tier_rank=20, category=Category.ECONOMY, language=Language.ENGLISH,
        method=SourceMethod.RSS, enabled=True, credibility=90,
        fetch_interval_minutes=30, timeout_seconds=30, max_retries=2,
        polite_delay_seconds=3, status=SourceStatus.OK, consecutive_failures=0,
    )
    defaults.update(overrides)
    return Source(**defaults)


def make_article(article_id: int = 1, title: str = "Petrol up Rs2 per litre",
                 source: Source | None = None, **overrides) -> Article:
    source = source or make_source()
    defaults = dict(
        id=article_id, source_id=source.id,
        url=f"https://www.brecorder.com/news/{article_id}",
        url_canonical=f"https://www.brecorder.com/news/{article_id}",
        url_hash=f"h{article_id}", title=title, title_key="k",
        published_at=NOW, fetched_at=NOW,
        original_language=Language.ENGLISH,
        translation_status=TranslationStatus.NOT_NEEDED,
        analysis_status=AnalysisStatus.PENDING, analysis_attempts=0,
        body_status=ExtractionStatus.PENDING, body_attempts=0,
    )
    defaults.update(overrides)
    article = Article(**defaults)
    article.source = source
    return article


class StubClient:
    """A PoliteClient that answers from a script and counts what was asked."""

    def __init__(self, answer=None) -> None:
        self.answer = answer or (lambda url: FetchResult(
            url=url, ok=True, status=200, content=PAGE.encode(),
            content_type="text/html",
        ))
        self.requested: list[str] = []

    def get(self, url, **kwargs):
        self.requested.append(url)
        return self.answer(url)

    def close(self):
        return None


class StubDb:
    """Just enough Session for the extractor: a content store and a commit."""

    def __init__(self) -> None:
        self.content: dict[int, ArticleContent] = {}
        self.added: list = []
        self.commits = 0

    def get(self, model, key):
        if model is ArticleContent:
            return self.content.get(key)
        return None

    def add(self, row):
        self.added.append(row)
        if isinstance(row, ArticleContent):
            self.content[row.article_id] = row

    def commit(self):
        self.commits += 1


@pytest.fixture
def db() -> StubDb:
    return StubDb()


# -- the states an article can end in ----------------------------------------


def test_a_fetched_article_stores_its_text(db) -> None:
    article = make_article()
    client = StubClient()
    status = extract_one(db, article, client, ExtractStats())

    assert status == ExtractionStatus.DONE
    assert article.body_status == ExtractionStatus.DONE
    assert article.body_error is None
    assert db.content[1].char_count > extract.MIN_BODY_CHARS
    assert "Rs313" in db.content[1].body


def test_robots_disallowed_is_recorded_and_never_retried(db) -> None:
    """Not a failure. Nothing is broken, the publisher has answered, and
    asking again tomorrow would be rude rather than useful."""
    article = make_article()
    client = StubClient(lambda url: FetchResult(url=url, ok=False, disallowed=True))
    status = extract_one(db, article, client, ExtractStats())

    assert status == ExtractionStatus.DISALLOWED
    assert "robots" in article.body_error
    assert article.body_status not in (
        ExtractionStatus.PENDING, ExtractionStatus.FAILED
    ), "a disallowed page must not come back round the queue"


def test_a_network_failure_is_retryable(db) -> None:
    article = make_article()
    client = StubClient(lambda url: FetchResult(url=url, ok=False, status=503, error="bad gateway"))
    status = extract_one(db, article, client, ExtractStats())

    assert status == ExtractionStatus.FAILED
    assert article.body_attempts == 1
    assert "503" in article.body_error


def test_a_thin_page_is_empty_rather_than_stored(db) -> None:
    """A cookie banner, a paywall stub or a navigation menu. Storing it would
    be worse than storing nothing: analysis would read it as the article."""
    article = make_article()
    client = StubClient(lambda url: FetchResult(
        url=url, ok=True, status=200,
        content=b"<html><body><p>Subscribe to read this article.</p></body></html>",
    ))
    status = extract_one(db, article, client, ExtractStats())

    assert status == ExtractionStatus.EMPTY
    assert 1 not in db.content
    assert "characters extracted" in article.body_error


def test_a_headline_the_filter_drops_is_never_fetched(db) -> None:
    """The whole reason extraction is a separate pass rather than part of the
    feed handler: a cricket report must not cost a publisher a page view."""
    article = make_article(title="Pakistan win the T20 series after last-ball six")
    client = StubClient()
    status = extract_one(db, article, client, ExtractStats())

    assert status == ExtractionStatus.SKIPPED
    assert client.requested == [], "nothing should have been requested"
    assert article.body_attempts == 0


def test_an_official_source_is_fetched_however_bare_its_headline(db) -> None:
    """A regulator's "Notification No. 4(3)/2026" carries no keyword at all,
    and is exactly the kind of page the estimator needs."""
    article = make_article(
        title="Notification No. 4(3)/2026", source=make_source(tier="1", tier_rank=10)
    )
    client = StubClient()
    assert extract_one(db, article, client, ExtractStats()) == ExtractionStatus.DONE
    assert len(client.requested) == 1


def test_a_malformed_page_fails_rather_than_raising(db, monkeypatch) -> None:
    def explode(html, url):
        raise ValueError("that is not HTML")

    monkeypatch.setattr(extract, "extract_article", explode)
    article = make_article()
    status = extract_one(db, article, StubClient(), ExtractStats())

    assert status == ExtractionStatus.FAILED
    assert "ValueError" in article.body_error


# -- the budget --------------------------------------------------------------


class BudgetDb(StubDb):
    """A StubDb that also answers the extractor's queue query."""

    def __init__(self, articles) -> None:
        super().__init__()
        self.articles = articles

    def scalars(self, statement):
        class Rows:
            def __init__(self, rows):
                self.rows = rows

            def __iter__(self):
                return iter(self.rows)

        return Rows(self.articles)

    def execute(self, statement):
        class Rows:
            def all(self):
                return []

        return Rows()


def run_with(articles, budget, monkeypatch, client=None):
    client = client or StubClient()
    monkeypatch.setattr(extract, "PoliteClient", lambda *a, **k: client)
    db = BudgetDb(articles)
    stats = run_extraction(db, budget=budget)
    return stats, client


def test_the_run_budget_is_a_hard_ceiling(monkeypatch) -> None:
    """The cap on how much of a publisher's bandwidth one pass can take."""
    sources = [make_source(id=i, slug=f"s{i}", domain=f"s{i}.pk") for i in range(1, 11)]
    articles = [
        make_article(article_id=i, source=sources[i % 10]) for i in range(1, 41)
    ]
    stats, client = run_with(articles, budget=12, monkeypatch=monkeypatch)

    assert len(client.requested) == 12, "the budget was not honoured"
    assert stats.fetched == 12


def test_one_prolific_source_cannot_consume_the_whole_run(monkeypatch) -> None:
    """Without a per-source cap, a newspaper publishing forty stories in an
    hour takes the entire budget and the regulators -- whose figures the
    estimator actually needs -- wait for the next pass."""
    loud = make_source(id=1, slug="loud", domain="loud.pk")
    articles = [make_article(article_id=i, source=loud) for i in range(1, 31)]
    stats, client = run_with(articles, budget=25, monkeypatch=monkeypatch)

    assert len(client.requested) == extract.PER_SOURCE_BUDGET
    assert stats.fetched == extract.PER_SOURCE_BUDGET


def test_a_source_serving_errors_cannot_burn_the_run_on_retries(monkeypatch) -> None:
    """The per-source cap counts fetches, not successes."""
    broken = make_source(id=1, slug="broken", domain="broken.pk")
    articles = [make_article(article_id=i, source=broken) for i in range(1, 31)]
    client = StubClient(lambda url: FetchResult(url=url, ok=False, status=500, error="boom"))
    stats, client = run_with(articles, budget=25, monkeypatch=monkeypatch, client=client)

    assert len(client.requested) == extract.PER_SOURCE_BUDGET
    assert stats.failed == extract.PER_SOURCE_BUDGET


def test_skipped_headlines_do_not_spend_the_budget(monkeypatch) -> None:
    """A filtered headline costs no request, so it must not count against the
    budget either -- otherwise a feed full of sport would starve the run."""
    source = make_source()
    articles = [
        make_article(article_id=i, title="Cricket: Pakistan win the T20 series", source=source)
        for i in range(1, 9)
    ] + [make_article(article_id=99, title="Petrol up Rs2 per litre", source=source)]

    stats, client = run_with(articles, budget=3, monkeypatch=monkeypatch)
    assert stats.skipped == 8
    assert len(client.requested) == 1, "the real article should still have been reached"
    assert stats.stored == 1


def test_an_empty_queue_does_not_open_a_connection(monkeypatch) -> None:
    client = StubClient()
    monkeypatch.setattr(extract, "PoliteClient", lambda *a, **k: client)
    stats = run_extraction(BudgetDb([]), budget=10)
    assert stats.considered == 0
    assert client.requested == []


# -- the queue ---------------------------------------------------------------


class _CompilingDb(StubDb):
    """Compiles the queue query against PostgreSQL instead of running it."""

    def __init__(self) -> None:
        super().__init__()
        self.statements: list[str] = []

    def scalars(self, statement):
        from sqlalchemy.dialects import postgresql

        self.statements.append(str(statement.compile(dialect=postgresql.dialect())))
        return []


def test_an_article_analysis_is_waiting_for_is_fetched_whatever_its_age() -> None:
    """The deadlock. `pending_articles` holds an article back until its body
    is settled, and this queue used to look back a day. An article that
    slipped past that unfetched -- the worker was down, or extraction was
    broken -- was never analysed, never matched, and never would have been:
    each queue waited for the other for ever. The window still keeps old,
    already-analysed news from being re-fetched; it no longer applies to an
    article the rest of the pipeline is waiting on."""
    from app.sources.extract import needs_body

    db = _CompilingDb()
    needs_body(db)

    sql = db.statements[0]
    assert "articles.analysis_status" in sql, sql
    assert " OR " in sql, "the age cut must be an alternative, not a requirement"
    assert "articles.fetched_at >=" in sql, "already-analysed articles still get the window"


# -- analysis waits for it ---------------------------------------------------


def test_an_article_knows_whether_analysis_will_see_its_text() -> None:
    assert make_article(body_status=ExtractionStatus.DONE).has_body
    assert not make_article(body_status=ExtractionStatus.EMPTY).has_body


@pytest.mark.parametrize(
    "status,settled",
    [
        (ExtractionStatus.PENDING, False),
        (ExtractionStatus.DONE, True),
        (ExtractionStatus.EMPTY, True),
        (ExtractionStatus.FAILED, True),
        (ExtractionStatus.DISALLOWED, True),
        (ExtractionStatus.SKIPPED, True),
    ],
)
def test_analysis_waits_only_while_the_body_is_still_coming(
    status: ExtractionStatus, settled: bool
) -> None:
    """Analysing early would spend a Groq call on a headline and mark the
    article done, so the text would arrive with nothing left to do. But an
    article the extractor has given up on must not be stuck for ever -- it is
    analysed on its headline, which is what the product did before."""
    assert make_article(body_status=status).body_settled is settled


# -- the filter's vocabulary must cover what businesses depend on ------------


def test_every_commodity_a_business_depends_on_survives_the_filter() -> None:
    """A word missing from the pre-filter's vocabulary drops the article
    before anybody sees it, however central that input is to somebody's trade.

    Three real Business Recorder stories -- copper, gold and world food prices
    -- were lost exactly that way: the industry table said manufacturers
    depend on copper, and the filter had never heard of it. The two lists have
    to agree, and this is what makes them.
    """
    from app.analysis.prefilter import prefilter
    from app.business.industries import INDUSTRIES

    missed: list[str] = []
    for industry in INDUSTRIES:
        for commodity in industry.commodities:
            # The shape a Pakistani price story actually takes.
            headline = f"{commodity.capitalize()} prices rise in local market"
            if not prefilter(headline, None, "2"):
                missed.append(f"{industry.slug}:{commodity}")

    assert not missed, (
        "these are dependencies in app/business/industries.py that the "
        f"pre-filter would drop on the headline: {sorted(set(missed))}"
    )


def test_the_filter_still_refuses_what_it_should() -> None:
    """Widening a keyword list is how a filter stops filtering. The News
    International's feed is domestic politics, and none of it belongs here."""
    from app.analysis.prefilter import prefilter

    for headline in (
        "PML-N hopeful of winning polls as it begins electioneering",
        "Former interior minister dies at 70",
        "Pakistan win the T20 series after last-ball six",
        "Actress announces wedding date",
    ):
        assert not prefilter(headline, None, "2"), headline

"""Tests for the admin portal: access control, and that every template renders.

The template tests matter more than they look. Jinja is not type-checked, so a
renamed field or a filter applied to the wrong thing is invisible until
somebody opens the page -- and the admin pages are exactly what somebody opens
when something else has already gone wrong. Rendering each one against
hand-built objects catches that at test time.

No database. The pages are rendered directly from the template environment
with the context the route would have passed, and the access-control tests
only touch routes that redirect before any query runs.
"""

from __future__ import annotations

import datetime as dt
import warnings

import pytest

from app.admin.stats import (
    AnalysisQuality,
    BodyCoverage,
    JobHealth,
    LlmSummary,
    PipelineSummary,
    SourceCounts,
    TranslationSummary,
    WorkerHealth,
)
from app.models.content import Article, ArticleCompany, ExtractedFact
from app.models.enums import (
    AnalysisStatus,
    Category,
    EventType,
    Language,
    LlmPurpose,
    Sentiment,
    SourceMethod,
    SourceStatus,
    Topic,
    TranslationStatus,
    Urgency,
)
from app.models.monitoring import LlmCallLog, TranslationLog
from app.models.source import Source, SourceFetchLog
from app.models.user import User
from app.web.templates import templates

NOW = dt.datetime.now(dt.UTC)


# -- fixtures built by hand, not from a database -----------------------------


@pytest.fixture
def admin() -> User:
    return User(
        id=1, email="admin@example.pk", full_name="Admin", password_hash="x", is_admin=True
    )


@pytest.fixture
def source() -> Source:
    return Source(
        id=1,
        slug="brecorder-com",
        name="Business Recorder",
        domain="brecorder.com",
        tier="2",
        tier_rank=20,
        category=Category.ECONOMY,
        language=Language.ENGLISH,
        method=SourceMethod.RSS,
        feed_url="https://www.brecorder.com/feeds/markets",
        page_url=None,
        enabled=True,
        enabled_override=None,
        credibility=90,
        fetch_interval_minutes=30,
        timeout_seconds=30,
        max_retries=2,
        polite_delay_seconds=3,
        status=SourceStatus.OK,
        consecutive_failures=0,
        last_attempt_at=NOW - dt.timedelta(minutes=4),
        last_new_item_at=NOW - dt.timedelta(minutes=40),
        last_error=None,
        notes="Feed rss, found by declared, 30 entries.",
    )


@pytest.fixture
def article(source: Source) -> Article:
    row = Article(
        id=42,
        source_id=1,
        url="https://www.brecorder.com/news/40123456",
        url_canonical="https://www.brecorder.com/news/40123456",
        url_hash="abc",
        title="Petrol up Rs2, diesel sees Re1 decline per litre",
        title_key="decline diesel litre petrol re1 rs2 see up",
        published_at=NOW - dt.timedelta(hours=3),
        fetched_at=NOW - dt.timedelta(hours=2),
        original_language=Language.ENGLISH,
        translation_status=TranslationStatus.NOT_NEEDED,
        analysis_status=AnalysisStatus.DONE,
        analysis_attempts=1,
        analysed_at=NOW - dt.timedelta(hours=2),
        relevant=True,
        pakistan_relevant=True,
        topic=Topic.FUEL,
        category=Category.ENERGY,
        event_type=EventType.PRICE_CHANGE,
        urgency=Urgency.HIGH,
        sentiment=Sentiment.NEGATIVE,
        summary="The government raised petrol by Rs2 per litre and cut diesel by Re1.",
        overridden_by_admin=False,
    )
    row.source = source
    row.facts = [
        ExtractedFact(
            id=1,
            article_id=42,
            commodity="petrol",
            direction=None,
            magnitude=2,
            unit="PKR_per_litre",
            previous_value=251.5,
            new_value=253.5,
            evidence="The government has increased the price of petrol by Rs2 per litre.",
        )
    ]
    row.companies = [
        ArticleCompany(id=1, article_id=42, name="Pakistan State Oil", normalized_name="pso")
    ]
    row.cities = []
    row.industries = []
    return row


def render(name: str, **context) -> str:
    """Render an admin template the way the route would.

    `request` is in the context because Jinja2Templates puts it there; the
    admin templates do not use it, but url_for would need it if one ever did.
    """
    base = {
        "request": None,
        "admin": context.pop("admin", None),
        "active": "overview",
        "csrf_token": "test-token",
        "message": None,
    }
    base.update(context)
    return templates.env.get_template(f"admin/{name}.html").render(**base)


# -- every page renders, both with data and with none ------------------------


def test_the_admin_stylesheet_is_built_from_the_current_templates() -> None:
    """The stylesheet is compiled ahead of time by web/scripts/build-admin-css.mjs
    and carries a fingerprint of every class attribute it was built from.
    Change a class in app/templates/admin without rebuilding and this fails,
    which is the only way a stale stylesheet gets noticed before an admin
    sees an unstyled box. Run `npm run build:admin-css` in web/ to fix it.

    The fingerprint is computed here exactly as the script computes it: the
    class attributes, Jinja tags removed, split on whitespace, unique, sorted.
    """
    import hashlib
    import re

    from app.web.templates import STATIC_DIR, TEMPLATE_DIR

    tokens: set[str] = set()
    for path in sorted((TEMPLATE_DIR / "admin").glob("*.html"), key=lambda p: p.name):
        for attribute in re.findall(r'class="([^"]*)"', path.read_text(encoding="utf-8")):
            bare = re.sub(r"\{\{.*?\}\}|\{%.*?%\}", " ", attribute, flags=re.DOTALL)
            tokens.update(token for token in bare.split() if token)
    expected = hashlib.sha256("\n".join(sorted(tokens)).encode()).hexdigest()

    stylesheet = (STATIC_DIR / "css" / "admin.css").read_text(encoding="utf-8")
    found = re.search(r"templates:([0-9a-f]{64})", stylesheet)
    assert found, "admin.css carries no fingerprint; rebuild it"
    assert found.group(1) == expected, (
        "app/static/css/admin.css is older than app/templates/admin: "
        "run `npm run build:admin-css` in web/"
    )


def test_the_login_page_renders() -> None:
    html = templates.env.get_template("admin/login.html").render(error=None, next="/admin")
    assert "Sign in" in html
    assert "create-admin" in html, "the page should say how to make an account"


def test_the_login_page_shows_an_error_without_revealing_anything() -> None:
    html = templates.env.get_template("admin/login.html").render(
        error="Those details were not accepted.", next="/admin"
    )
    assert "not accepted" in html
    # The message must not distinguish "no such account" from "wrong password".
    assert "password" not in html.lower().split("those details")[0]


def test_the_overview_renders_with_an_empty_database(admin: User) -> None:
    """The state the portal is actually in on day one. It must not divide by
    zero or claim things it cannot know."""
    html = render(
        "overview",
        admin=admin,
        db_ok=True,
        db_error=None,
        worker=WorkerHealth(),
        jobs=[],
        sources=SourceCounts(),
        pipeline=PipelineSummary(hours=24),
        llm=LlmSummary(hours=24),
        quality=AnalysisQuality(),
        topics=[],
        incidents=[],
        groq_configured=False,
        groq_model="llama-3.3-70b-versatile",
    )
    assert "No calls to Groq yet" in html
    assert "no key" in html


def test_the_overview_renders_with_data(admin: User) -> None:
    html = render(
        "overview",
        admin=admin,
        db_ok=True,
        db_error=None,
        worker=WorkerHealth(last_heartbeat_at=NOW - dt.timedelta(seconds=30), seconds_since=30),
        jobs=[
            JobHealth(
                job_id="collect",
                last_started_at=NOW - dt.timedelta(minutes=5),
                ok=True,
                items_processed=37,
                runs_24h=96,
            )
        ],
        sources=SourceCounts(total=55, enabled=8, by_status={"ok": 7, "failing": 1}, silent=2),
        pipeline=PipelineSummary(
            hours=24, stages={"collected": 340, "analysed": 118}, pending=12, done=118
        ),
        llm=LlmSummary(
            hours=24, calls=412, ok=409, rate_limited=3, avg_latency_ms=1900, total_tokens=201_322
        ),
        quality=AnalysisQuality(analysed=118, overridden=4, relevant=61, facts_total=22),
        topics=[("fuel", 14), ("exchange_rate", 9)],
        incidents=[],
        groq_configured=True,
        groq_model="llama-3.3-70b-versatile",
    )
    assert "412" in html
    assert "fuel" in html
    assert "99.3%" in html, "success rate should be computed from the real counts"


def test_the_health_page_renders(admin: User) -> None:
    html = render(
        "health",
        admin=admin,
        active="health",
        db_ok=False,
        db_error="connection refused",
        worker=WorkerHealth(),
        jobs=[],
        incidents=[],
        silent=[],
        environment="development",
        timezone="Asia/Karachi",
        email_provider="console",
        groq_configured=False,
        groq_model="llama-3.3-70b-versatile",
    )
    assert "down" in html
    assert "connection refused" in html
    assert "nothing is actually sent" in html, "console email must be flagged, not look live"


def test_the_sources_page_renders(admin: User, source: Source) -> None:
    html = render(
        "sources",
        admin=admin,
        active="sources",
        sources=[source],
        counts=SourceCounts(total=55, enabled=8, by_status={"ok": 7}, silent=1),
        silent=[],
    )
    assert "Business Recorder" in html
    assert "Disable" in html


def test_a_source_switched_off_by_an_admin_says_so(admin: User, source: Source) -> None:
    source.enabled_override = False
    html = render(
        "sources",
        admin=admin,
        active="sources",
        sources=[source],
        counts=SourceCounts(),
        silent=[],
    )
    assert "switched off by an admin" in html
    assert "Enable" in html


def test_the_source_detail_page_renders(admin: User, source: Source) -> None:
    html = render(
        "source_detail",
        admin=admin,
        active="sources",
        source=source,
        fetches=[
            SourceFetchLog(
                id=1,
                source_id=1,
                started_at=NOW - dt.timedelta(minutes=5),
                ok=True,
                http_status=200,
                response_ms=430,
                items_found=30,
                items_new=4,
            )
        ],
    )
    assert "brecorder.com" in html
    assert "430 ms" in html


def test_the_pipeline_page_renders(admin: User) -> None:
    html = render(
        "pipeline",
        admin=admin,
        active="pipeline",
        summary=PipelineSummary(hours=24, stages={"collected": 340, "analysed": 118}, done=118),
        coverage=BodyCoverage(
            counts={"done": 180, "pending": 90, "empty": 40, "skipped": 30},
            worst_sources=[("The News International", 60, 0), ("Business Recorder", 80, 55)],
        ),
        runs=[
            {
                "run_id": "0123456789abcdef",
                "occurred_at": NOW - dt.timedelta(minutes=10),
                "stages": {"collected": 40, "analysed": 22, "relevant": 9},
            }
        ],
        quality=AnalysisQuality(analysed=118, overridden=4),
        topics=[("fuel", 14)],
        hours=24,
    )
    assert "01234567" in html
    assert "collected" in html


def test_the_groq_page_renders_failures_with_the_raw_reply(admin: User) -> None:
    """Reading what the model said is the only way to fix a prompt, so the
    page has to show it."""
    html = render(
        "llm",
        admin=admin,
        active="llm",
        summary=LlmSummary(hours=24, calls=10, ok=8, invalid_json=2, avg_latency_ms=1500),
        failures=[
            LlmCallLog(
                id=1,
                article_id=42,
                purpose=LlmPurpose.ANALYSIS,
                model="llama-3.3-70b-versatile",
                started_at=NOW - dt.timedelta(minutes=20),
                ok=False,
                invalid_json=True,
                retry_count=1,
                error="groq did not return parsable JSON",
                raw_response="I cannot analyse this article.",
            )
        ],
        by_hour=[(NOW - dt.timedelta(hours=1), 12)],
        hours=24,
        groq_model="llama-3.3-70b-versatile",
        providers=PROVIDERS,
        search=SEARCH,
    )
    assert "I cannot analyse this article." in html
    assert "bad JSON" in html


#: What `websearch.ledger()` hands the page: this month's search credits.
SEARCH = {
    "configured": True, "provider": "tavily", "period": "2026-12", "used": 120,
    "limit": 900, "per_user_limit": 30, "readers": 4, "exhausted": False,
}

#: What `llm.describe()` hands the page: the tier, and one row per deep task.
PROVIDERS = {
    "groq": {"configured": True, "model": "openai/gpt-oss-120b"},
    "gemini": {"configured": True, "model": "gemini-3.5-flash", "tier": "free"},
    "deep_tasks": ["business_profile", "social_intelligence"],
    "deep_task_provider": "gemini",
    "routing": [
        {
            "task": "business_profile",
            "provider": "groq",
            "business_data": True,
            "reason": "the owner's own description of the business",
        },
        {
            "task": "social_intelligence",
            "provider": "gemini",
            "business_data": False,
            "reason": "a competitor's public posts; nothing of the reader's",
        },
    ],
}


def test_the_llm_page_says_which_tier_and_where_each_task_goes(admin: User) -> None:
    """On the free tier a reader's business data stays on Groq. The admin
    should be able to see that rule applied, task by task, not infer it."""
    html = render(
        "llm",
        admin=admin,
        active="llm",
        summary=LlmSummary(hours=24, calls=0, ok=0, invalid_json=0, avg_latency_ms=0),
        failures=[],
        by_hour=[],
        hours=24,
        groq_model="openai/gpt-oss-120b",
        providers=PROVIDERS,
        search=SEARCH,
    )
    assert "tier: free" in html
    assert "business_profile" in html and "business data" in html
    assert "social_intelligence" in html
    assert "GEMINI_TIER=paid" in html
    assert "120 of 900" in html, "the search ledger is on the same page"


def test_the_translation_page_shows_both_languages(admin: User) -> None:
    html = render(
        "translations",
        admin=admin,
        active="translations",
        summary=TranslationSummary(hours=168, attempts=3, done=3),
        rows=[
            TranslationLog(
                id=1,
                article_id=42,
                from_language=Language.URDU,
                to_language=Language.ENGLISH,
                status=TranslationStatus.DONE,
                started_at=NOW - dt.timedelta(hours=1),
                latency_ms=2100,
                original_snippet="حکومت نے پیٹرول کی قیمت میں 2 روپے اضافہ کر دیا",
                translated_snippet="The government raised the petrol price by Rs2.",
            )
        ],
    )
    assert "حکومت" in html
    assert 'dir="rtl"' in html, "Urdu must be rendered right to left"
    assert "The government raised" in html


def test_the_articles_list_renders(admin: User, article: Article) -> None:
    html = render(
        "articles",
        admin=admin,
        active="articles",
        articles=[article],
        total=1,
        offset=0,
        page_size=50,
        topics=list(Topic),
        statuses=list(AnalysisStatus),
        filters={"status": "", "topic": "", "relevant": "", "q": ""},
    )
    assert "Petrol up Rs2" in html
    assert "analysed" in html


def test_the_articles_list_renders_when_empty(admin: User) -> None:
    html = render(
        "articles",
        admin=admin,
        active="articles",
        articles=[],
        total=0,
        offset=0,
        page_size=50,
        topics=list(Topic),
        statuses=list(AnalysisStatus),
        filters={"status": "", "topic": "", "relevant": "", "q": ""},
    )
    assert "No articles match" in html


def test_the_article_page_shows_the_evidence_for_every_figure(
    admin: User, article: Article
) -> None:
    html = render(
        "article_detail",
        admin=admin,
        active="articles",
        article=article,
        topics=list(Topic),
        urgencies=list(Urgency),
        llm_calls=[],
    )
    assert "The government has increased the price of petrol" in html
    assert "Nothing above was calculated" in html


def test_the_article_page_never_shows_the_body_text(admin: User, article: Article) -> None:
    """The legal rule does not stop applying because the reader is an admin."""
    html = render(
        "article_detail",
        admin=admin,
        active="articles",
        article=article,
        topics=list(Topic),
        urgencies=list(Urgency),
        llm_calls=[],
    )
    assert "article's own text is not shown" in html


def test_a_prefiltered_article_explains_itself(admin: User, article: Article) -> None:
    article.analysis_status = AnalysisStatus.SKIPPED
    article.summary = None
    article.relevant = False
    article.prefilter_reason = "not business news: cricket"
    article.facts = []

    html = render(
        "article_detail",
        admin=admin,
        active="articles",
        article=article,
        topics=list(Topic),
        urgencies=list(Urgency),
        llm_calls=[],
    )
    assert "not business news: cricket" in html


# -- access control ----------------------------------------------------------


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return TestClient(app, follow_redirects=False)


@pytest.mark.parametrize(
    "path",
    [
        "/admin",
        "/admin/health",
        "/admin/sources",
        "/admin/pipeline",
        "/admin/articles",
        "/admin/llm",
        "/admin/translations",
        "/admin/coefficients",
    ],
)
def test_every_admin_page_needs_a_session(client, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 303
    assert response.headers["location"].startswith("/admin/login")


def test_the_page_you_wanted_is_remembered(client) -> None:
    response = client.get("/admin/sources")
    assert "next=/admin/sources" in response.headers["location"]


def test_the_login_page_is_reachable_without_a_session(client) -> None:
    assert client.get("/admin/login").status_code == 200


def test_a_timestamp_follows_the_configured_timezone_not_a_hard_coded_one(
    monkeypatch,
) -> None:
    """The filter was called `karachi`, and the name was the bug.

    It always read TIMEZONE and always honoured it, so a deployment set to
    Asia/Dubai had templates full of `| karachi` rendering Gulf time --
    right by accident, and reading as though it were right on purpose. The
    same failure as the hard-coded "Rs" literals the currency work removed.

    This asserts the behaviour rather than the rename, so that putting a
    literal zone back inside the function would fail even if the name stayed
    honest.
    """
    import datetime as dt

    from app.config import get_settings
    from app.web.templates import local

    noon_utc = dt.datetime(2026, 6, 1, 12, 0, tzinfo=dt.UTC)

    get_settings.cache_clear()
    monkeypatch.setenv("TIMEZONE", "Asia/Karachi")
    assert local(noon_utc, "%H:%M") == "17:00"

    get_settings.cache_clear()
    monkeypatch.setenv("TIMEZONE", "Asia/Dubai")
    assert local(noon_utc, "%H:%M") == "16:00"

    get_settings.cache_clear()


def test_no_template_filter_is_named_after_one_market() -> None:
    """The guard on the rename. A filter called after a city is a filter
    somebody will eventually believe converts to that city."""
    from app.web.templates import templates

    for name in templates.env.filters:
        assert "karachi" not in name.lower(), name


def test_the_root_is_not_the_admin_portal(client) -> None:
    """It redirected to /admin while the portal was the only thing built, and
    that was worth undoing: the admin portal is not something a stranger
    should be pointed at, and a redirect confirms it is there.

    This application no longer serves "/" at all -- Next does, and answers it
    with the customer frontend. What must stay true is the part that was
    always the point: whatever "/" does here, it does not lead to /admin.
    """
    response = client.get("/")
    assert response.status_code == 404, "Next serves the root now"
    assert "/admin" not in response.headers.get("location", "")


def test_the_health_endpoint_stays_public_and_says_nothing_sensitive(client) -> None:
    """Docker's healthcheck calls it unauthenticated, so it must not leak."""
    response = client.get("/health")
    assert response.status_code in (200, 503)
    body = response.json()
    assert set(body) == {"status", "checks", "uptime_seconds", "time"}
    assert "version" not in body


# -- the impact estimator ----------------------------------------------------


def _coefficient_rows():
    """The coefficients page's rows, built the way the query returns them."""
    from app.admin.stats import CoefficientRow
    from app.impact.coefficients import DEFAULTS
    from app.models.impact import ImpactCoefficient

    rows = []
    for index, item in enumerate(DEFAULTS[:3], start=1):
        rows.append(
            CoefficientRow(
                row=ImpactCoefficient(
                    id=index,
                    topic=item.topic,
                    key=item.key,
                    industry=item.industry,
                    value_low=item.low,
                    value_high=item.high,
                    unit=item.unit,
                    description=item.description,
                    source_note=item.source_note,
                ),
                default_low=item.low,
                default_high=item.high,
            )
        )
    # One that an admin has retuned, so the page's "edited" marking is covered.
    rows[1].row.value_low = 0.10
    return rows


def _estimate_summary():
    from app.admin.stats import EstimateSummary

    return EstimateSummary(
        total=120,
        estimated=74,
        unestimable=46,
        by_reason=[("We need to know roughly what share of your costs goes on fuel", 30),
                   ("The article gives the new rate but not the one it replaced", 16)],
        by_topic=[("fuel", 60), ("exchange_rate", 40), ("tax_fbr", 20)],
        by_confidence=[("medium", 50), ("low", 24)],
    )


def test_the_coefficients_page_renders(admin: User) -> None:
    html = render(
        "coefficients", admin=admin, active="coefficients",
        rows=_coefficient_rows(), missing=[], summary=_estimate_summary(),
    )
    assert "fuel_passthrough" in html
    assert "working assumption" in html.lower()


def test_the_coefficients_page_marks_what_an_admin_has_changed(admin: User) -> None:
    """A retuned system otherwise looks exactly like a fresh one, and nobody
    can tell which numbers have been touched."""
    html = render(
        "coefficients", admin=admin, active="coefficients",
        rows=_coefficient_rows(), missing=[], summary=_estimate_summary(),
    )
    assert "edited" in html
    assert "as shipped" in html


def test_the_coefficients_page_says_editing_does_not_rewrite_old_estimates(
    admin: User,
) -> None:
    """The guarantee that makes the dials safe to touch: every estimate keeps
    a copy of the values it was made with."""
    html = render(
        "coefficients", admin=admin, active="coefficients",
        rows=_coefficient_rows(), missing=[], summary=_estimate_summary(),
    )
    assert "does not rewrite one already" in html


def test_the_coefficients_page_names_dials_with_no_row_to_edit(admin: User) -> None:
    from app.impact.coefficients import DEFAULTS

    html = render(
        "coefficients", admin=admin, active="coefficients",
        rows=[], missing=list(DEFAULTS[:2]), summary=_estimate_summary(),
    )
    assert "cannot be edited" in html
    assert "migration is outstanding" in html


def test_the_coefficients_page_renders_with_nothing_in_the_database(admin: User) -> None:
    from app.admin.stats import EstimateSummary

    html = render(
        "coefficients", admin=admin, active="coefficients",
        rows=[], missing=[], summary=EstimateSummary(),
    )
    assert "No coefficients in the database" in html


# -- do we have the article, or only the headline? ---------------------------


def test_the_pipeline_page_leads_with_body_coverage(admin: User) -> None:
    """The number that was missing while the product spent three phases
    analysing headlines. Every other stage looked healthy throughout."""
    from app.admin.stats import BodyCoverage, PipelineSummary

    html = render(
        "pipeline", admin=admin, active="pipeline",
        summary=PipelineSummary(hours=24, stages={"collected": 340}, done=118),
        coverage=BodyCoverage(
            counts={"done": 180, "pending": 90, "empty": 40},
            worst_sources=[("The News International", 60, 0)],
        ),
        runs=[], quality=AnalysisQuality(), topics=[], hours=24,
    )
    assert "only the headline" in html
    assert "With body text" in html
    assert "The News International" in html


def test_a_source_we_cannot_read_at_all_is_called_out(admin: User) -> None:
    """A publisher at zero is a paywall or a JavaScript-rendered site. That is
    a decision for a person, not something worth retrying for ever."""
    from app.admin.stats import BodyCoverage, PipelineSummary

    html = render(
        "pipeline", admin=admin, active="pipeline",
        summary=PipelineSummary(hours=24, stages={}, done=0),
        coverage=BodyCoverage(counts={"done": 0, "empty": 50},
                              worst_sources=[("Paywalled Daily", 50, 0)]),
        runs=[], quality=AnalysisQuality(), topics=[], hours=24,
    )
    assert "paywall" in html.lower()
    assert "could not read" in html


def test_body_coverage_survives_an_empty_week(admin: User) -> None:
    """Dividing by zero on an admin page at the moment somebody is trying to
    find out why nothing is working."""
    from app.admin.stats import BodyCoverage, PipelineSummary

    html = render(
        "pipeline", admin=admin, active="pipeline",
        summary=PipelineSummary(hours=24, stages={}, done=0),
        coverage=BodyCoverage(), runs=[], quality=AnalysisQuality(), topics=[], hours=24,
    )
    assert "With body text" in html


def test_coverage_does_not_count_articles_we_chose_not_to_fetch(admin: User) -> None:
    """The flaw that produced a wrong conclusion.

    The first version counted every collected article as the denominator, so
    The News International -- whose feed is largely sport -- showed 7/30 and
    read as a publisher whose pages we could not open. Twenty-three of those
    thirty were never requested: our own headline filter had skipped them,
    correctly.

    A number that mixes "we chose not to ask" with "we asked and failed"
    cannot answer whether a source is broken, which is the only question the
    panel exists for.
    """
    import inspect

    from app.admin.stats import body_coverage

    source = inspect.getsource(body_coverage)
    assert '"SKIPPED"' not in source, "skipped articles must not reach the denominator"
    assert 'attempted = ("DONE", "EMPTY", "FAILED", "DISALLOWED")' in source

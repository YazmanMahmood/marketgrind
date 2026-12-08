"""What the customer pages are built from.

The pages themselves are Next now, and these tests went with them: a Jinja
template that no longer exists cannot be rendered, and asserting on markup
this repository does not serve would be a test of nothing.

What is left is the part that was never about rendering -- the objects a page
is built from, and the arithmetic underneath them. `distinct_changes` is the
one to keep in mind: three papers covering one OGRA revision produce three
estimates of the same rupees, and adding them up tells a reader their diesel
bill moved three times as far as it did. That guarantee does not care which
frontend draws it.

The rules that *were* about what reaches a reader -- that a publisher's text
never leaves this application, that a bounced address is not quietly
resubscribed -- moved to tests/test_api.py, where the data is decided. That
is a better place for them than a template: a frontend rewrite cannot
silently drop an assertion made against the JSON.

Still no database. The flows that genuinely need Postgres are a separate job.
"""

from __future__ import annotations

import datetime as dt
import warnings
from decimal import Decimal

import pytest

from app.models.content import Article
from app.models.enums import (
    AnalysisStatus,
    BusinessSize,
    Category,
    EventType,
    Language,
    MatchReason,
    RevenueRange,
    Sentiment,
    SourceMethod,
    SourceStatus,
    Topic,
    TranslationStatus,
    Urgency,
)
from app.models.impact import ImpactEstimate
from app.models.matching import Match
from app.models.source import Source
from app.models.user import BusinessProfile, User
from app.users import feed

NOW = dt.datetime.now(dt.UTC)


# -- hand-built objects ------------------------------------------------------


@pytest.fixture
def source() -> Source:
    return Source(
        id=1, slug="brecorder-com", name="Business Recorder", domain="brecorder.com",
        tier="2", tier_rank=20, category=Category.ECONOMY, language=Language.ENGLISH,
        method=SourceMethod.RSS, enabled=True, credibility=90, fetch_interval_minutes=30,
        timeout_seconds=30, max_retries=2, polite_delay_seconds=3,
        status=SourceStatus.OK, consecutive_failures=0,
    )


@pytest.fixture
def user() -> User:
    person = User(
        id=7, email="owner@hussaintraders.pk", full_name="Imran Hussain",
        company_name="Hussain Traders", password_hash="x",
        digest_hour=8, digest_enabled=True, immediate_alerts_enabled=True,
    )
    person.profile = BusinessProfile(
        id=1, user_id=7, industry="construction", size=BusinessSize.SMALL,
        revenue_range=RevenueRange.R5M_25M, onboarding_completed_at=NOW,
        main_products="Precast concrete panels.", main_materials="Cement, steel rebar, diesel.",
    )
    return person


def make_article(source: Source, **overrides) -> Article:
    defaults = dict(
        id=42, source_id=1,
        url="https://www.brecorder.com/news/40123456",
        url_canonical="https://www.brecorder.com/news/40123456",
        url_hash="h42",
        title="Govt raises petrol price by Rs2, reduces diesel rate by Re1",
        title_key="k", published_at=NOW - dt.timedelta(hours=2),
        fetched_at=NOW - dt.timedelta(hours=2),
        original_language=Language.ENGLISH,
        translation_status=TranslationStatus.NOT_NEEDED,
        analysis_status=AnalysisStatus.DONE, analysis_attempts=1,
        relevant=True, pakistan_relevant=True, topic=Topic.FUEL,
        category=Category.ENERGY, event_type=EventType.PRICE_CHANGE,
        urgency=Urgency.HIGH, sentiment=Sentiment.NEGATIVE,
        summary="The government raised petrol by Rs2 per litre and cut diesel by Re1.",
        overridden_by_admin=False,
    )
    defaults.update(overrides)
    article = Article(**defaults)
    article.source = source
    article.facts = []
    article.cities = []
    article.industries = []
    article.companies = []
    return article


def make_item(article: Article, reason=MatchReason.TOPIC, value="fuel", read=False,
              saved=False) -> feed.FeedItem:
    match = Match(
        id=1, user_id=7, article_id=article.id, reason=reason,
        matched_value=value, matched_at=NOW,
        read_at=NOW if read else None,
        bookmarked_at=NOW if saved else None,
    )
    return feed.FeedItem(match=match, article=article)



# -- feed objects ------------------------------------------------------------


def test_an_item_knows_whether_it_is_urgent(source: Source) -> None:
    assert make_item(make_article(source)).is_urgent
    assert not make_item(make_article(source, urgency=Urgency.LOW)).is_urgent


def test_an_admin_correction_decides_urgency(source: Source) -> None:
    """effective_urgency, not urgency. A correction that the dashboard ignores
    is a correction that achieved nothing."""
    article = make_article(source, urgency=Urgency.LOW)
    article.override_urgency = Urgency.HIGH
    assert make_item(article).is_urgent


def test_an_item_knows_whether_it_has_been_read(source: Source) -> None:
    assert make_item(make_article(source)).unread
    assert not make_item(make_article(source), read=True).unread


@pytest.mark.parametrize(
    "hour,expected",
    [(3, "Good morning"), (9, "Good morning"), (13, "Good afternoon"), (20, "Good evening")],
)
def test_the_greeting_follows_pakistan_time(hour: int, expected: str) -> None:
    """Not UTC. A reader in Karachi opening the page at 9 am local should not
    be greeted with "good morning" five hours out of step."""
    from app.config import get_settings

    local = dt.datetime.now(get_settings().tz).replace(hour=hour, minute=0)
    assert feed.greeting(local.astimezone(dt.UTC)) == expected



# -- access control ----------------------------------------------------------


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return TestClient(app, follow_redirects=False)



def test_the_admin_portal_still_redirects_to_its_own_login(client) -> None:
    """Admin and customer share one session mechanism now, but not one login
    page, and a stranger guessing /admin must not learn anything."""
    assert client.get("/admin").headers["location"].startswith("/admin/login")



# -- counting a change once ---------------------------------------------------

def test_one_change_reported_by_three_outlets_is_counted_once(user: User) -> None:
    """The guarantee the old pair of dashboard tests protected, moved to where
    the summing now happens.

    Three papers covering one OGRA revision produce three estimates of the
    same rupees. Adding them up would tell a reader their diesel bill moved
    three times as far as it did.
    """
    from app.users.overview import Item, distinct_changes

    def priced(article_id: int, story_id: int | None, amount: str = "9600"):
        article = Article(
            id=article_id, source_id=1, url=f"https://x.invalid/{article_id}",
            url_canonical="c", url_hash=f"h{article_id}", title="Petrol up Rs2",
            title_key="k", published_at=NOW, fetched_at=NOW, story_id=story_id,
            original_language=Language.ENGLISH,
            translation_status=TranslationStatus.NOT_NEEDED,
            analysis_status=AnalysisStatus.DONE, analysis_attempts=1,
            topic=Topic.FUEL, urgency=Urgency.HIGH,
        )
        estimate = ImpactEstimate(
            user_id=7, article_id=article_id, topic=Topic.FUEL, estimated=True,
            impact_low_amount=Decimal("6200"), impact_high_amount=Decimal(amount),
        )
        return Item(article=article, match=make_item(article).match, estimate=estimate)

    three_reports = distinct_changes([priced(1, 10), priced(2, 10), priced(3, 10)])
    assert len(three_reports) == 1, "three reports of one revision counted three times"


def test_two_genuinely_different_changes_are_both_counted(user: User) -> None:
    """The other half. Deduplicating too eagerly would hide a real cost."""
    from app.users.overview import Item, distinct_changes

    def priced(article_id: int, story_id: int, topic: Topic, amount: str):
        article = Article(
            id=article_id, source_id=1, url=f"https://x.invalid/{article_id}",
            url_canonical="c", url_hash=f"h{article_id}", title="A change",
            title_key="k", published_at=NOW, fetched_at=NOW, story_id=story_id,
            original_language=Language.ENGLISH,
            translation_status=TranslationStatus.NOT_NEEDED,
            analysis_status=AnalysisStatus.DONE, analysis_attempts=1,
            topic=topic, urgency=Urgency.MEDIUM,
        )
        estimate = ImpactEstimate(
            user_id=7, article_id=article_id, topic=topic, estimated=True,
            impact_low_amount=Decimal("1000"), impact_high_amount=Decimal(amount),
        )
        return Item(article=article, match=make_item(article).match, estimate=estimate)

    both = distinct_changes([
        priced(1, 10, Topic.FUEL, "9600"),
        priced(2, 11, Topic.COMMODITY_PRICES, "4400"),
    ])
    assert len(both) == 2


def test_an_article_with_no_story_still_deduplicates_on_its_figure(user: User) -> None:
    """Not every article joins a story. Two estimates of the same amount on
    the same topic in one week are one change reported twice."""
    from app.users.overview import Item, distinct_changes

    def priced(article_id: int):
        article = Article(
            id=article_id, source_id=1, url=f"https://x.invalid/{article_id}",
            url_canonical="c", url_hash=f"h{article_id}", title="Petrol up",
            title_key="k", published_at=NOW, fetched_at=NOW, story_id=None,
            original_language=Language.ENGLISH,
            translation_status=TranslationStatus.NOT_NEEDED,
            analysis_status=AnalysisStatus.DONE, analysis_attempts=1,
            topic=Topic.FUEL, urgency=Urgency.HIGH,
        )
        estimate = ImpactEstimate(
            user_id=7, article_id=article_id, topic=Topic.FUEL, estimated=True,
            impact_low_amount=Decimal("6200"), impact_high_amount=Decimal("9600"),
        )
        return Item(article=article, match=make_item(article).match, estimate=estimate)

    assert len(distinct_changes([priced(1), priced(2)])) == 1

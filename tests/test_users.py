"""Tests for the customer-facing pages.

No database, so these cover the two things that do not need one: that every
page renders against hand-built objects, and that access control and form
handling behave before any query runs. The flows that genuinely need Postgres
-- registering, onboarding, reading a feed -- are Phase 10, against a test
database.

The rendering tests earn their keep: Jinja is not type-checked, and a renamed
field on a model is invisible until somebody opens the page.
"""

from __future__ import annotations

import datetime as dt
import warnings
from decimal import Decimal

import pytest

from app.models.content import Article, ArticleCity, ArticleIndustry, ExtractedFact
from app.models.enums import (
    AnalysisStatus,
    BusinessSize,
    Category,
    Direction,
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
from app.models.user import BusinessProfile, Session, TrackedCompany, User
from app.users import feed
from app.users.routes import COMMON_CITIES, INDUSTRIES, _enum, _int, _split
from app.web.templates import templates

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


def render(name: str, user: User | None, **context) -> str:
    base = {
        "request": None, "user": user, "active": None,
        "csrf_token": "test-token", "flash": None, "flash_tone": "info",
    }
    base.update(context)
    return templates.env.get_template(name).render(**base)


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


# -- form helpers ------------------------------------------------------------


def test_free_text_lists_are_split_on_commas_and_newlines() -> None:
    assert _split("Lucky Cement, Pakistan State Oil") == ["Lucky Cement", "Pakistan State Oil"]
    assert _split("Hub\nNooriabad,  Gadoon ") == ["Hub", "Nooriabad", "Gadoon"]
    assert _split("") == []
    assert _split(None) == []


def test_a_bad_enum_value_falls_back_rather_than_raising() -> None:
    assert _enum("small", BusinessSize, BusinessSize.MICRO) == BusinessSize.SMALL
    assert _enum("enormous", BusinessSize, BusinessSize.MICRO) == BusinessSize.MICRO
    assert _enum(None, BusinessSize, BusinessSize.MICRO) == BusinessSize.MICRO


def test_numbers_from_a_form_are_clamped() -> None:
    """These reach a database column with a CHECK constraint on it, so the
    clamp is what stops a hand-edited form producing a 500."""
    assert _int("8", 8, 0, 23) == 8
    assert _int("99", 8, 0, 23) == 23
    assert _int("-5", 8, 0, 23) == 0
    assert _int("eight", 8, 0, 23) == 8


# -- every page renders ------------------------------------------------------


def test_the_landing_page_renders_for_a_stranger() -> None:
    html = render("marketing/home.html", None)
    assert "Get started" in html
    assert "Sign in" in html


def test_the_landing_page_is_honest_about_the_numbers() -> None:
    """The claim that matters, and the one we must not quietly drop."""
    html = render("marketing/home.html", None)
    assert "Numbers we read, not numbers we invented" in html


def test_the_login_page_renders() -> None:
    assert "Sign in" in render("auth/login.html", None, error=None, next="/dashboard")


def test_the_login_page_shows_one_message_for_every_failure() -> None:
    html = render("auth/login.html", None, error="Those details were not accepted.",
                  next="/dashboard")
    assert "not accepted" in html


def test_the_register_page_shows_field_errors(user: User) -> None:
    html = render(
        "auth/register.html", None,
        errors={"email": "There is already an account with this address. Sign in instead."},
        values={"email": "taken@company.pk"},
    )
    assert "already an account" in html
    assert 'value="taken@company.pk"' in html, "a failed form must not lose what was typed"


def _onboarding(profile=None) -> str:
    from app.business.industries import INDUSTRIES as INDUSTRY_TABLE
    from app.models.enums import BusinessType

    return render(
        "onboarding.html", None,
        industries=INDUSTRY_TABLE, cities=COMMON_CITIES, topics=list(Topic),
        sizes=list(BusinessSize), types=list(BusinessType),
        revenues=list(RevenueRange), errors={}, profile=profile,
    )


def test_onboarding_renders_and_says_it_can_be_changed() -> None:
    html = _onboarding()
    assert "Tell us about your business" in html
    assert "changed later in settings" in html, "fear of permanence is what stops people"
    assert "Construction and building materials" in html
    # Real estate is its own trade now, not a clause on the builder's row.
    assert "Property and real estate" in html


def test_onboarding_asks_only_the_questions_this_industry_would_recognise() -> None:
    """A retailer asked about cement learns that the product does not
    understand them, which is a worse first impression than asking nothing.

    Every industry's questions are in the markup; Alpine shows one set. The
    guarantee under test is that they are scoped at all -- that a question is
    tied to the industry that asks it rather than shown to everybody.
    """
    html = _onboarding()
    assert "x-show=\"industry === 'logistics'\"" in html
    assert "x-show=\"industry === 'retail'\"" in html
    assert "Fleet size" in html and "Product categories" in html
    # The fleet question must sit inside the logistics block, not loose.
    fleet = html.index("Fleet size")
    logistics = html.index("x-show=\"industry === 'logistics'\"")
    retail = html.index("x-show=\"industry === 'retail'\"")
    assert logistics < fleet < retail, "the fleet question escaped its industry"


def test_an_empty_form_still_produces_a_working_account() -> None:
    """An empty form was previously avoided by pre-ticking boxes. The topics
    are now filled in from the industry instead, which is better: a haulier
    gets fuel and road closures rather than whatever we guessed suited
    everybody.

    This is the guarantee, tested where it now lives.
    """
    from app.business.industries import industry_by_slug

    for slug in ("logistics", "construction", "retail", "technology"):
        topics = industry_by_slug(slug).topics
        assert len(topics) >= 4, f"{slug} would start with an near-empty feed"


def make_overview(user: User, **overrides):
    """An Overview the way the route would hand it to the template."""
    from app.business.industries import dependencies_for
    from app.users.overview import Overview

    base = {"dependencies": dependencies_for(user.profile), "can_price": True}
    base.update(overrides)
    return Overview(**base)


def make_overview_item(article: Article, estimate=None, **match_kwargs):
    from app.users.overview import Item

    item = make_item(article, **match_kwargs)
    return Item(article=article, match=item.match, estimate=estimate)


def test_the_dashboard_renders_with_alerts(user: User, source: Source) -> None:
    overview = make_overview(
        user,
        risks=[make_overview_item(make_article(source))],
        recent=[make_overview_item(make_article(source))],
        total_items=2, urgent_count=1, specific_count=1,
    )
    html = render("dashboard.html", user, active="dashboard", overview=overview,
                  greeting="Good morning", unread=2)

    assert "Good morning, Imran" in html
    assert "What needs your attention" in html
    assert "Govt raises petrol price" in html


def test_the_dashboard_leads_with_what_changed(user: User, source: Source) -> None:
    """The brief's thirty-second test: a reader must see what moved, whether
    it is about them, and what it may cost, without scrolling into prose."""
    estimate = ImpactEstimate(
        user_id=7, article_id=42, topic=Topic.FUEL, estimated=True,
        impact_low_amount=Decimal("6200"), impact_high_amount=Decimal("9600"),
        impact_low_pct=Decimal("0.0007"), impact_high_pct=Decimal("0.0011"),
    )
    overview = make_overview(
        user,
        risks=[make_overview_item(make_article(source), estimate)],
        total_items=1, urgent_count=1, specific_count=1, priced_count=1,
        exposure_low=6200.0, exposure_high=9600.0,
    )
    html = render("dashboard.html", user, active="dashboard", overview=overview,
                  greeting="Good morning", unread=0)

    assert "Needs attention" in html
    assert "Cost exposure" in html
    assert "Rs 6,200" in html
    assert "you follow fuel" in html.lower(), "every card says why it reached you"


def test_an_empty_dashboard_is_reassuring_not_broken(user: User) -> None:
    """A new account sees this, and "quiet" must not read as "it failed"."""
    html = render("dashboard.html", user, active="dashboard",
                  overview=make_overview(user), greeting="Good morning", unread=0)

    assert "Nothing yet" in html
    assert "usually good news" in html
    assert "Review what you watch" in html


def test_the_dashboard_charts_only_what_this_business_depends_on(
    user: User, source: Source
) -> None:
    """A logistics company is shown diesel, not the cement index. Charting
    everything we happen to hold is how a dashboard becomes a terminal."""
    from app.users.overview import Indicator

    overview = make_overview(
        user,
        recent=[make_overview_item(make_article(source))],
        total_items=1,
        indicators=[
            Indicator(
                commodity="petrol", unit="PKR per litre", because="petrol",
                points=[(dt.date(2026, 11, 1), 250.0), (dt.date(2026, 12, 1), 253.5)],
            )
        ],
    )
    html = render("dashboard.html", user, active="dashboard", overview=overview,
                  greeting="Good morning", unread=0)

    assert "petrol" in html
    assert "253.5" in html
    assert "<path d=" in html, "the series should be drawn, not just listed"
    assert "+1.4%" in html


def test_a_single_reading_is_not_drawn_as_a_trend(user: User, source: Source) -> None:
    """One figure is a dot. Drawing it as a flat line asserts a stability the
    data does not show."""
    from app.users.overview import Indicator

    overview = make_overview(
        user,
        recent=[make_overview_item(make_article(source))], total_items=1,
        indicators=[Indicator(commodity="petrol", unit="PKR per litre",
                              points=[(dt.date(2026, 12, 1), 253.5)])],
    )
    html = render("dashboard.html", user, active="dashboard", overview=overview,
                  greeting="Good morning", unread=0)

    assert "not enough for a trend" in html
    assert "<path d=" not in html


def test_the_dashboard_says_what_is_missing_rather_than_inventing_it(
    user: User, source: Source
) -> None:
    """Clear empty states, and a way to act on them."""
    overview = make_overview(
        user, recent=[make_overview_item(make_article(source))],
        total_items=1, can_price=False,
    )
    html = render("dashboard.html", user, active="dashboard", overview=overview,
                  greeting="Good morning", unread=0)

    assert "/settings#costs" in html
    assert "no price history yet" in html


def test_the_exposure_figure_explains_that_it_is_a_sum(user: User, source: Source) -> None:
    """A total across events is a direction, not an invoice, and the page has
    to say so where somebody reads the number."""
    overview = make_overview(
        user, recent=[make_overview_item(make_article(source))],
        total_items=1, priced_count=2, exposure_low=5000.0, exposure_high=9000.0,
    )
    html = render("dashboard.html", user, active="dashboard", overview=overview,
                  greeting="Good morning", unread=0)

    assert "a direction, not an invoice" in html


def test_the_alerts_page_renders(user: User, source: Source) -> None:
    html = render(
        "alerts.html", user, active="alerts",
        items=[make_item(make_article(source))], total=1, offset=0,
        page_size=feed.PAGE_SIZE, topics=list(Topic), urgencies=list(Urgency),
        filters={"topic": "", "urgency": "", "unread": "", "saved": "", "q": ""},
    )
    assert "Govt raises petrol price" in html
    assert "Filter" in html


def test_the_alerts_page_renders_when_nothing_matches(user: User) -> None:
    html = render(
        "alerts.html", user, active="alerts", items=[], total=0, offset=0,
        page_size=feed.PAGE_SIZE, topics=list(Topic), urgencies=list(Urgency),
        filters={"topic": "fuel", "urgency": "", "unread": "", "saved": "", "q": ""},
    )
    assert "Nothing matches" in html


def test_an_alert_shows_the_evidence_for_every_figure(user: User, source: Source) -> None:
    article = make_article(source)
    article.facts = [
        ExtractedFact(
            id=1, article_id=42, commodity="petrol", direction=Direction.UP,
            magnitude=Decimal("2"), unit="PKR_per_litre",
            previous_value=Decimal("251.50"), new_value=Decimal("253.50"),
            evidence="The government has increased the price of petrol by Rs2 per litre.",
        )
    ]
    html = render("alert_detail.html", user, active="alerts", item=make_item(article))

    assert "The government has increased the price of petrol" in html
    assert "Nothing here was calculated" in html


def test_an_alert_never_shows_the_publishers_text(user: User, source: Source) -> None:
    """The rule holds on a customer page exactly as it does in the admin
    portal and in an email."""
    from app.models.content import ArticleContent

    body = "PARAGRAPH FROM THE ORIGINAL ARTICLE THAT MUST NEVER BE SHOWN"
    article = make_article(source)
    article.content = ArticleContent(article_id=42, body=body, char_count=len(body))

    html = render("alert_detail.html", user, active="alerts", item=make_item(article))
    assert body not in html
    assert "Read it at Business Recorder" in html, "the link out is how they read the article"


def test_an_alert_says_why_it_was_sent(user: User, source: Source) -> None:
    item = make_item(make_article(source), reason=MatchReason.COMPANY, value="Lucky Cement")
    html = render("alert_detail.html", user, active="alerts", item=item)

    assert "you track Lucky Cement" in html
    assert "Change what you follow" in html


def test_an_alert_with_no_figures_says_it_cannot_estimate(user: User, source: Source) -> None:
    """The brief's rule, on the page the reader actually looks at: when a
    figure is missing we say so rather than inventing one.

    The reason is carried on the estimate row rather than worked out in the
    template, so what the reader is told is the same sentence the estimator
    wrote down -- and the same one the admin portal counts.
    """
    article = make_article(source)
    article.facts = []
    estimate = ImpactEstimate(
        user_id=7, article_id=42, topic=Topic.FUEL, estimated=False,
        unestimable_reason=(
            "We cannot estimate the cost of this one: the article gives no "
            "figure to work from."
        ),
    )
    html = render(
        "alert_detail.html", user, active="alerts",
        item=make_item(article), estimate=estimate,
    )
    assert "cannot estimate" in html


def test_an_alert_on_an_unpriceable_topic_shows_no_cost_card(
    user: User, source: Source
) -> None:
    """A SECP circular has nothing to price. An empty "what this costs you"
    card would read as something having failed rather than as an honest
    limit, so the card is absent entirely."""
    article = make_article(source, topic=Topic.REGULATION_SECP)
    html = render("alert_detail.html", user, active="alerts", item=make_item(article))
    assert "What this costs you" not in html


def test_a_translated_alert_shows_both_headlines(user: User, source: Source) -> None:
    article = make_article(
        source,
        title="حکومت کا پیٹرولیم مصنوعات کی نئی قیمتوں کا اعلان",
        title_translated="Government announces new petroleum prices",
        original_language=Language.URDU,
    )
    html = render("alert_detail.html", user, active="alerts", item=make_item(article))

    assert "Government announces new petroleum prices" in html
    assert 'dir="rtl"' in html
    assert "The original headline" in html


def _company_row(**overrides):
    from app.competitors.timeline import CompanyRow
    from app.models.enums import CompanyRelationship, WatchStatus

    company = TrackedCompany(
        id=1, user_id=7, name="Lucky Cement", normalized_name="lucky cement",
        enabled=True, mention_count=3, last_mentioned_at=NOW,
        status=WatchStatus.CONFIRMED,
        relationship_type=CompanyRelationship.COMPETITOR,
    )
    defaults = {"company": company, "mentions": 3, "developments": 0, "latest": None}
    defaults.update(overrides)
    return CompanyRow(**defaults)


def _companies_page(**overrides) -> str:
    context = {
        "companies": [_company_row()], "suggestions": [], "developments": [],
        "groq_ready": True,
    }
    context.update(overrides)
    return render("companies.html", None, active="companies", **context)


def test_the_companies_page_renders(user: User) -> None:
    html = _companies_page()
    assert "Lucky Cement" in html
    assert "3 mentions" in html


def test_the_companies_page_renders_when_empty(user: User) -> None:
    html = _companies_page(companies=[])
    assert "Not watching anyone yet" in html


def test_a_suggestion_is_shown_as_a_question_not_a_competitor(user: User) -> None:
    """The resolution of "suggest competitors" against "do not invent
    competitors": a proposed name is asked about, never asserted."""
    from app.models.enums import WatchStatus

    suggested = TrackedCompany(
        id=2, user_id=7, name="Maple Leaf Cement", normalized_name="maple leaf cement",
        status=WatchStatus.SUGGESTED, sector="cement",
        suggestion_note="Cement producer operating in Punjab.",
    )
    html = _companies_page(companies=[], suggestions=[suggested])

    assert "Are these your competitors?" in html
    assert "Maple Leaf Cement" in html
    assert "Cement producer operating in Punjab." in html
    assert "Not a competitor" in html, "there must be a way to say no"
    assert "We have made no claim about any of them" in html


def test_the_comparison_has_no_column_we_cannot_evidence(user: User) -> None:
    """No revenue, market share or pricing column. A column invites a value,
    and we have no source for any of them."""
    html = _companies_page()
    comparison = html[html.index("Side by side"):html.index("Manage")]

    for forbidden in ("Revenue", "Market share", "Headcount", "Valuation"):
        assert forbidden not in comparison, f"{forbidden} has no evidence behind it"
    assert "rather leave a column out" in comparison


def test_a_development_is_shown_with_the_sentence_it_came_from(
    user: User, source: Source
) -> None:
    """Every claim about a company carries its evidence and its source."""
    from app.models.enums import DevelopmentKind, Verification
    from app.models.user import CompanyDevelopment

    development = CompanyDevelopment(
        id=1, tracked_company_id=1, article_id=42, kind=DevelopmentKind.EXPANSION,
        verification=Verification.REPORTED,
        headline="Commissioning a new line at Pezu",
        evidence="The company put the cost of the expansion at Rs 42 billion.",
        occurred_on=dt.date(2026, 12, 1),
    )
    html = _companies_page(
        developments=[(development, _company_row().company, make_article(source))]
    )

    assert "Commissioning a new line at Pezu" in html
    assert "put the cost of the expansion at Rs 42 billion" in html
    assert "Business Recorder" in html


def test_an_assessment_is_labelled_as_one(user: User, source: Source) -> None:
    """The brief's rule: distinguish verified facts from AI assessments."""
    from app.models.enums import DevelopmentKind, Verification
    from app.models.user import CompanyDevelopment

    development = CompanyDevelopment(
        id=1, tracked_company_id=1, article_id=42, kind=DevelopmentKind.EXPANSION,
        verification=Verification.ASSESSED,
        headline="Capacity growth suggests confidence in demand",
        evidence="A spokesperson said the line would add 3.1 million tonnes.",
        occurred_on=dt.date(2026, 12, 1),
    )
    html = _companies_page(
        developments=[(development, _company_row().company, make_article(source))]
    )
    assert "our reading" in html


def test_the_company_page_says_what_it_does_not_know(user: User) -> None:
    """"Data unavailable" rather than a guess, which is the whole difference
    between a competitor profile and a guess with a logo on it."""
    html = render(
        "company_detail.html", None, active="companies",
        company=_company_row().company, developments=[],
    )
    assert "Not recorded" in html
    assert "Nothing reported yet" in html
    assert "no revenue, headcount or market-share row" in html


def test_the_settings_page_renders(user: User) -> None:
    html = render(
        "settings.html", user, active="settings", profile=user.profile,
        industries=INDUSTRIES, sizes=list(BusinessSize), revenues=list(RevenueRange),
        topics=list(Topic), cities=COMMON_CITIES,
        chosen_topics={"fuel", "exchange_rate"}, chosen_cities=["Lahore"],
        other_cities=[], sessions=[], this_session=None,
    )
    assert "Daily digest" in html
    assert "08:00" in html
    assert "Hussain Traders" in html


def test_settings_explains_an_unsubscribe_and_offers_a_way_back(user: User) -> None:
    user.email_suppressed_at = NOW
    user.email_suppressed_reason = "unsubscribed"
    html = render(
        "settings.html", user, active="settings", profile=user.profile,
        industries=INDUSTRIES, sizes=list(BusinessSize), revenues=list(RevenueRange),
        topics=list(Topic), cities=COMMON_CITIES, chosen_topics=set(),
        chosen_cities=[], other_cities=[], sessions=[], this_session=None,
    )
    assert "not sending you email" in html
    assert "start again" in html


def test_a_bounced_address_is_not_offered_a_way_back(user: User) -> None:
    """A bounce means the address is broken. Sending to it again damages our
    standing with every mailbox provider, so the page says to get in touch
    rather than offering a switch."""
    user.email_suppressed_at = NOW
    user.email_suppressed_reason = "bounced"
    html = render(
        "settings.html", user, active="settings", profile=user.profile,
        industries=INDUSTRIES, sizes=list(BusinessSize), revenues=list(RevenueRange),
        topics=list(Topic), cities=COMMON_CITIES, chosen_topics=set(),
        chosen_cities=[], other_cities=[], sessions=[], this_session=None,
    )
    assert "bounced" in html
    assert "start again" not in html


def test_settings_marks_the_device_you_are_using(user: User) -> None:
    current = Session(id="abc", user_id=7, created_at=NOW,
                      expires_at=NOW + dt.timedelta(days=14),
                      user_agent="Mozilla/5.0 (Windows NT 10.0)")
    other = Session(id="def", user_id=7, created_at=NOW - dt.timedelta(days=2),
                    expires_at=NOW + dt.timedelta(days=12), user_agent="Chrome on Android")

    html = render(
        "settings.html", user, active="settings", profile=user.profile,
        industries=INDUSTRIES, sizes=list(BusinessSize), revenues=list(RevenueRange),
        topics=list(Topic), cities=COMMON_CITIES, chosen_topics=set(),
        chosen_cities=[], other_cities=[], sessions=[current, other],
        this_session="abc",
    )
    assert "this device" in html
    assert "Sign out everywhere else" in html


# -- access control ----------------------------------------------------------


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return TestClient(app, follow_redirects=False)


@pytest.mark.parametrize(
    "path", ["/dashboard", "/alerts", "/alerts/1", "/companies", "/settings", "/welcome"]
)
def test_every_private_page_needs_a_session(client, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 303
    assert response.headers["location"].startswith("/login")


def test_the_page_you_wanted_is_remembered(client) -> None:
    assert "next=/alerts" in client.get("/alerts").headers["location"]


@pytest.mark.parametrize("path", ["/", "/login", "/register"])
def test_public_pages_are_reachable(client, path: str) -> None:
    assert client.get(path).status_code == 200


def test_a_signed_out_post_does_not_change_anything(client) -> None:
    """No session means no CSRF token to match, and the dependency refuses it
    before the body ever runs."""
    for path in ("/settings/email", "/settings/costs", "/companies", "/alerts/1/save"):
        response = client.post(path, data={"csrf_token": "forged"})
        assert response.status_code == 303
        assert response.headers["location"].startswith("/login")


@pytest.mark.parametrize(
    "rogue",
    [
        "https://evil.example",
        "//evil.example",
        "http://evil.example/login",
        "\\evil.example",
        "/\evil.example",
        "",
        None,
    ],
)
def test_a_rogue_next_parameter_cannot_send_somebody_off_site(rogue) -> None:
    """An open redirect on a login page is a phishing tool: the link is ours,
    the login is ours, and the victim lands elsewhere with their guard down."""
    from app.users.routes import safe_next

    assert safe_next(rogue) == "/dashboard"


@pytest.mark.parametrize("wanted", ["/alerts", "/settings", "/alerts/42", "/alerts?topic=fuel"])
def test_a_legitimate_next_parameter_is_honoured(wanted: str) -> None:
    from app.users.routes import safe_next

    assert safe_next(wanted) == wanted


def test_the_admin_portal_still_redirects_to_its_own_login(client) -> None:
    """Admin and customer share one session mechanism now, but not one login
    page, and a stranger guessing /admin must not learn anything."""
    assert client.get("/admin").headers["location"].startswith("/admin/login")


# -- the cost estimator on the customer pages --------------------------------


def test_a_percentage_from_a_form_is_clamped_rather_than_rejected() -> None:
    """These reach columns with a CHECK constraint on them, so a hand-edited
    form sending 500 must produce a sensible number rather than a 500 page."""
    from app.users.routes import _percent

    assert _percent("20") == 20
    assert _percent("500") == 100
    assert _percent("-5") == 0
    assert _percent("twenty", current=35) == 35
    assert _percent("", current=35) == 35, "an empty box keeps what was there"


def test_a_blank_money_field_is_none_rather_than_zero() -> None:
    """The difference matters: "we have not asked what you owe" and "you owe
    nothing" produce different estimates, and the card says which it is."""
    from app.users.routes import _money

    assert _money("") is None
    assert _money(None) is None
    assert _money("0") == 0
    assert _money("1,500,000") == 1_500_000, "people type money with commas"
    assert _money("Rs 2500") == 2500
    assert _money("lots") is None


def test_the_settings_page_asks_for_what_the_estimator_needs(user: User) -> None:
    html = render(
        "settings.html", user, active="settings", profile=user.profile,
        industries=INDUSTRIES, sizes=list(BusinessSize), revenues=list(RevenueRange),
        topics=list(Topic), cities=COMMON_CITIES, chosen_topics=set(),
        chosen_cities=[], other_cities=[], sessions=[], this_session=None,
    )
    assert "Fuel and transport (%)" in html
    assert "What you owe the bank" in html
    assert 'action="/settings/costs"' in html


def test_the_settings_page_explains_why_the_questions_are_worth_answering(
    user: User,
) -> None:
    """The one form in the product where filling a box in visibly buys the
    reader something. Saying so is the difference between it being filled in
    and being skipped."""
    html = render(
        "settings.html", user, active="settings", profile=user.profile,
        industries=INDUSTRIES, sizes=list(BusinessSize), revenues=list(RevenueRange),
        topics=list(Topic), cities=COMMON_CITIES, chosen_topics=set(),
        chosen_cities=[], other_cities=[], sessions=[], this_session=None,
    )
    assert "makes an estimate possible that was not before" in html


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

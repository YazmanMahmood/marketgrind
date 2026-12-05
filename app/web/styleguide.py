"""The style guide, served only outside production.

Its job is to make Phase 7 easy and consistent: every component in the design
system on one page, with the markup beside it, so a new page is assembled from
things that already exist rather than invented and then styled by hand.

It is also where light and dark are checked. The theme toggle in the header
switches the whole page, including every example below, because the examples
use the same custom properties as everything else.

Nothing here touches the database. The sample article and figures are built in
Python and are obviously fictional, so the guide works on a laptop with no
Postgres running.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.design.tokens import COLOURS, DARK_COLOURS
from app.impact.coefficients import Coefficients, defaults_for
from app.impact.engine import as_row
from app.impact.formulas import FactView, Outcome, fuel
from app.impact.profile import exposure_of
from app.models.content import Article, ExtractedFact
from app.models.enums import (
    AnalysisStatus,
    BusinessSize,
    Category,
    Direction,
    EventType,
    Language,
    RevenueRange,
    Sentiment,
    SourceMethod,
    SourceStatus,
    Topic,
    TranslationStatus,
    Urgency,
)
from app.models.source import Source
from app.models.user import BusinessProfile
from app.web.templates import templates

router = APIRouter(tags=["design"], include_in_schema=False)


def _sample_source() -> Source:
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
        enabled=True,
        credibility=90,
        fetch_interval_minutes=30,
        timeout_seconds=30,
        max_retries=2,
        polite_delay_seconds=3,
        status=SourceStatus.OK,
        consecutive_failures=0,
    )


def _sample_article(
    article_id: int,
    title: str,
    topic: Topic,
    urgency: Urgency,
    summary: str,
    language: Language = Language.ENGLISH,
    title_translated: str | None = None,
) -> Article:
    now = dt.datetime.now(dt.UTC)
    article = Article(
        id=article_id,
        source_id=1,
        url="https://example.invalid/sample",
        url_canonical="https://example.invalid/sample",
        url_hash=f"sample-{article_id}",
        title=title,
        title_key=title.lower(),
        title_translated=title_translated,
        published_at=now - dt.timedelta(hours=article_id),
        fetched_at=now - dt.timedelta(hours=article_id),
        original_language=language,
        translation_status=TranslationStatus.NOT_NEEDED,
        analysis_status=AnalysisStatus.DONE,
        analysis_attempts=1,
        relevant=True,
        pakistan_relevant=True,
        topic=topic,
        category=Category.ENERGY,
        event_type=EventType.PRICE_CHANGE,
        urgency=urgency,
        sentiment=Sentiment.NEGATIVE,
        summary=summary,
        overridden_by_admin=False,
    )
    article.source = _sample_source()
    article.facts = []
    return article


def _sample_profile() -> BusinessProfile:
    """A fictional but complete business, for the estimate component.

    Obviously made up, like everything else on this page, and never written to
    the database -- the style guide has to work on a laptop with no Postgres.
    """
    return BusinessProfile(
        id=1,
        user_id=1,
        industry="construction",
        size=BusinessSize.SMALL,
        revenue_range=RevenueRange.R5M_25M,
        monthly_revenue_pkr=Decimal("12000000"),
        pct_raw_materials=Decimal("45"),
        pct_fuel_transport=Decimal("18"),
        pct_energy=Decimal("8"),
        pct_labour=Decimal("22"),
        pct_other=Decimal("7"),
        pct_imported_materials=Decimal("30"),
        pct_usd_exposure=Decimal("15"),
        has_foreign_debt=False,
        main_materials="Cement, steel rebar, diesel.",
    )


def _sample_estimates(facts: list[ExtractedFact]):
    """Two estimates, both produced by the real formulas.

    Not hand-written. A style guide showing a made-up sample of the one
    component whose entire job is honesty would be an odd thing to ship, and
    it would stop matching the moment the arithmetic changed. These run the
    same code path a user's alert does, minus the database.
    """
    coefficients = Coefficients(defaults_for(Topic.FUEL, "construction"))
    exposure = exposure_of(_sample_profile(), coefficients)
    views = [FactView.of(fact) for fact in facts]

    answered = fuel(views, exposure, coefficients)
    answered.assumptions = [*exposure.assumptions, *answered.assumptions]

    refused = Outcome.cannot(
        "We cannot estimate the cost of this one: the article gives no figure "
        "to work from."
    )
    return as_row(answered, Topic.FUEL), as_row(refused, Topic.FUEL)


@router.get("/style-guide", response_class=HTMLResponse)
def style_guide(request: Request) -> HTMLResponse:
    articles = [
        _sample_article(
            1,
            "Govt raises petrol price by Rs2, reduces diesel rate by Re1",
            Topic.FUEL,
            Urgency.HIGH,
            "The government raised petrol by Rs2 per litre and cut diesel by Re1 for the "
            "fortnight starting 5 December. Transport costs rise for petrol fleets; diesel "
            "fleets see a small saving.",
        ),
        _sample_article(
            2,
            "State Bank keeps the policy rate unchanged at 11pc",
            Topic.INTEREST_RATE_SBP,
            Urgency.MEDIUM,
            "The monetary policy committee held the rate, citing inflation within its "
            "forecast range. Borrowing costs are unchanged for now.",
        ),
        _sample_article(
            3,
            "Government announces new petroleum prices for the next three days",
            Topic.FUEL,
            Urgency.LOW,
            "An Urdu-language report of the same fortnightly revision.",
            language=Language.URDU,
            title_translated=None,
        ),
    ]
    # The third sample keeps its Urdu headline, to show right-to-left handling.
    articles[2].title = "حکومت کا اگلے 3 روز کیلئے پیٹرولیم مصنوعات کی نئی قیمتوں کا اعلان"

    facts = [
        ExtractedFact(
            id=1,
            article_id=1,
            commodity="petrol",
            direction=Direction.UP,
            magnitude=Decimal("2"),
            unit="PKR_per_litre",
            previous_value=Decimal("251.50"),
            new_value=Decimal("253.50"),
            effective_date=dt.date.today(),
            evidence="The government has increased the price of petrol by Rs2 per litre "
            "to Rs253.50, with effect from midnight.",
        ),
        ExtractedFact(
            id=2,
            article_id=1,
            commodity="high_speed_diesel",
            direction=Direction.DOWN,
            magnitude=Decimal("1"),
            unit="PKR_per_litre",
            previous_value=None,
            new_value=Decimal("256.75"),
            effective_date=None,
            evidence="The price of high speed diesel was reduced by Re1 to Rs256.75.",
        ),
    ]

    sample_estimate, unestimable = _sample_estimates(facts)

    return templates.TemplateResponse(
        request,
        "styleguide.html",
        {
            "user": None,
            "sample_estimate": sample_estimate,
            "unestimable": unestimable,
            "csrf_token": "",
            "active": None,
            "articles": articles,
            "facts": facts,
            "light_colours": sorted(COLOURS.items()),
            "dark_colours": sorted(DARK_COLOURS.items()),
            "urgencies": list(Urgency),
            "directions": list(Direction),
        },
    )

"""Tests for matching and for the emails it produces.

No database. The matching *rules* are pure functions over a user's interests
and an article's entities, and those are what decide whether somebody gets an
alert — so they are what is worth testing here. The parts that genuinely need
Postgres (the unique constraint that makes a duplicate alert impossible, the
claim-then-send ordering) are covered in Phase 10 against a test database.
"""

from __future__ import annotations

import datetime as dt
import warnings
from decimal import Decimal

import pytest

from app.alerts.matching import UserInterests, reason_for
from app.alerts.render import digest_subject, explain, render_digest, render_immediate
from app.models.content import Article, ExtractedFact
from app.models.enums import (
    AnalysisStatus,
    Category,
    Direction,
    EventType,
    Language,
    MatchReason,
    Sentiment,
    SourceMethod,
    SourceStatus,
    Topic,
    TranslationStatus,
    Urgency,
)
from app.models.matching import Match
from app.models.source import Source
from app.models.user import User

NOW = dt.datetime.now(dt.UTC)


# -- fixtures ----------------------------------------------------------------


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
        enabled=True,
        credibility=90,
        fetch_interval_minutes=30,
        timeout_seconds=30,
        max_retries=2,
        polite_delay_seconds=3,
        status=SourceStatus.OK,
        consecutive_failures=0,
    )


def make_article(
    source: Source,
    article_id: int = 42,
    title: str = "Govt raises petrol price by Rs2 per litre",
    topic: Topic = Topic.FUEL,
    urgency: Urgency = Urgency.HIGH,
    relevant: bool = True,
    summary: str = "The government raised petrol by Rs2 per litre and cut diesel by Re1.",
    language: Language = Language.ENGLISH,
    title_translated: str | None = None,
    facts: list | None = None,
) -> Article:
    article = Article(
        id=article_id,
        source_id=1,
        url="https://www.brecorder.com/news/40123456",
        url_canonical="https://www.brecorder.com/news/40123456",
        url_hash=f"h{article_id}",
        title=title,
        title_key=title.lower(),
        title_translated=title_translated,
        published_at=NOW - dt.timedelta(hours=2),
        fetched_at=NOW - dt.timedelta(hours=2),
        original_language=language,
        translation_status=TranslationStatus.NOT_NEEDED,
        analysis_status=AnalysisStatus.DONE,
        analysis_attempts=1,
        relevant=relevant,
        pakistan_relevant=True,
        topic=topic,
        category=Category.ENERGY,
        event_type=EventType.PRICE_CHANGE,
        urgency=urgency,
        sentiment=Sentiment.NEGATIVE,
        summary=summary,
        overridden_by_admin=False,
    )
    article.source = source
    article.facts = facts or []
    return article


@pytest.fixture
def user() -> User:
    return User(
        id=7,
        email="owner@hussaintraders.pk",
        full_name="Imran Hussain",
        password_hash="x",
        digest_hour=8,
    )


def make_match(reason: MatchReason = MatchReason.TOPIC, value: str = "fuel") -> Match:
    return Match(id=1, user_id=7, article_id=42, reason=reason, matched_value=value, matched_at=NOW)


# -- matching rules ----------------------------------------------------------


def test_a_followed_topic_matches(source: Source) -> None:
    article = make_article(source)
    interests = UserInterests(user_id=7, topics={"fuel"})

    reason, value = reason_for(article, interests, set(), set())
    assert reason == MatchReason.TOPIC
    assert value == "fuel"


def test_a_tracked_company_matches(source: Source) -> None:
    article = make_article(source, topic=Topic.COMMODITY_PRICES)
    interests = UserInterests(user_id=7, companies={"lucky cement": "Lucky Cement"})

    reason, value = reason_for(article, interests, {"lucky cement"}, set())
    assert reason == MatchReason.COMPANY
    assert value == "Lucky Cement", "the explanation uses the name the user typed"


def test_a_city_matches(source: Source) -> None:
    article = make_article(source, topic=Topic.ROAD_CLOSURE_PROTEST)
    interests = UserInterests(user_id=7, cities={"lahore"})

    reason, value = reason_for(article, interests, set(), {"lahore"})
    assert reason == MatchReason.CITY
    assert value == "Lahore"


def test_nothing_in_common_does_not_match(source: Source) -> None:
    article = make_article(source)
    interests = UserInterests(user_id=7, topics={"tax_fbr"}, cities={"karachi"})
    assert reason_for(article, interests, set(), {"lahore"}) is None


def test_a_company_match_beats_a_topic_match(source: Source) -> None:
    """Most specific wins. "You track Lucky Cement" explains itself far better
    than "you follow commodity prices", and the explanation is what the reader
    sees."""
    article = make_article(source)
    interests = UserInterests(
        user_id=7, topics={"fuel"}, companies={"pakistan state oil": "Pakistan State Oil"}
    )

    reason, _ = reason_for(article, interests, {"pakistan state oil"}, set())
    assert reason == MatchReason.COMPANY


def test_a_city_match_beats_a_topic_match(source: Source) -> None:
    article = make_article(source)
    interests = UserInterests(user_id=7, topics={"fuel"}, cities={"lahore"})

    reason, _ = reason_for(article, interests, set(), {"lahore"})
    assert reason == MatchReason.CITY


def test_the_chosen_company_is_the_same_on_every_run(source: Source) -> None:
    """Two runs must explain a match the same way, so the choice is sorted
    rather than whatever the set happened to yield first."""
    article = make_article(source)
    interests = UserInterests(
        user_id=7, companies={"attock refinery": "Attock Refinery", "pso": "PSO"}
    )

    reasons = {reason_for(article, interests, {"pso", "attock refinery"}, set())[1] for _ in range(20)}
    assert reasons == {"Attock Refinery"}


def test_an_admin_correction_decides_the_topic(source: Source) -> None:
    """effective_topic, not topic. An admin's judgement beats the model's, and
    matching has to honour that or the correction achieves nothing."""
    article = make_article(source, topic=Topic.OTHER)
    article.override_topic = Topic.FUEL
    article.overridden_by_admin = True

    interests = UserInterests(user_id=7, topics={"fuel"})
    assert reason_for(article, interests, set(), set())[0] == MatchReason.TOPIC


def test_a_commodity_price_article_needs_the_commodity_to_be_theirs(
    source: Source,
) -> None:
    """The cement-in-a-courier's-feed bug.

    A commodity price article says one thing: a commodity moved. To somebody
    who does not buy that commodity it says nothing at all. A logistics firm
    that ticked "Raw material prices" -- a reasonable thing to want -- was
    shown "Cement prices up Rs30 a bag", because the bare topic matched even
    though the dependency rule above had already declined.

    The docstring on `reason_for` has always claimed this worked: that a
    cement rise reaches a builder and not a software house "however the two
    of them have ticked their topics". The fallthrough made it untrue.
    """
    article = make_article(source, topic=Topic.COMMODITY_PRICES)
    haulier = UserInterests(
        user_id=7, topics={Topic.COMMODITY_PRICES.value, Topic.FUEL.value}
    )

    assert reason_for(article, haulier, set(), set(), {"cement"}, set()) is None


def test_a_commodity_they_do_buy_still_reaches_them(source: Source) -> None:
    """The other half. Refusing the topic must not refuse the dependency --
    that is the rule that was doing the work correctly all along."""
    from app.business.industries import dependencies_for
    from app.models.user import BusinessProfile

    profile = BusinessProfile(user_id=7, industry="logistics")
    article = make_article(source, topic=Topic.COMMODITY_PRICES)
    haulier = UserInterests(
        user_id=7,
        topics={Topic.COMMODITY_PRICES.value},
        dependencies=dependencies_for(profile),
    )

    outcome = reason_for(article, haulier, set(), set(), {"diesel"}, set())

    assert outcome is not None, "diesel is what a haulier buys"
    assert outcome[0] is MatchReason.DEPENDENCY


def test_other_topics_are_untouched_by_the_rule(source: Source) -> None:
    """Fuel is deliberately left alone: a fuel move reaches whoever moves
    anything, which is nearly everybody, and somebody who ticks it has asked
    for something real."""
    article = make_article(source, topic=Topic.FUEL)
    reader = UserInterests(user_id=7, topics={Topic.FUEL.value})

    outcome = reason_for(article, reader, set(), set(), set(), set())

    assert outcome is not None
    assert outcome[0] is MatchReason.TOPIC


def test_a_user_following_nothing_is_skipped() -> None:
    assert not UserInterests(user_id=7).follows_anything
    assert UserInterests(user_id=7, topics={"fuel"}).follows_anything


# -- how a match is explained ------------------------------------------------


def test_every_reason_reads_as_a_sentence() -> None:
    """An alert a reader cannot account for is an alert they resent."""
    assert explain(make_match(MatchReason.COMPANY, "Lucky Cement")) == "you track Lucky Cement"
    assert explain(make_match(MatchReason.CITY, "Lahore")) == "it affects Lahore"
    assert explain(make_match(MatchReason.TOPIC, "fuel")) == "you follow fuel"


# -- subject lines -----------------------------------------------------------


def test_the_subject_is_the_top_story_not_your_daily_digest(source: Source) -> None:
    """"Your daily digest" tells a reader nothing and teaches them to ignore
    it. The headline tells them whether to open it now."""
    pairs = [(make_match(), make_article(source))]
    subject = digest_subject(pairs, NOW)
    assert subject.startswith("Govt raises petrol price")
    assert "digest" not in subject.lower()


def test_more_stories_are_counted_in_the_subject(source: Source) -> None:
    pairs = [(make_match(), make_article(source, article_id=i)) for i in range(4)]
    assert digest_subject(pairs, NOW).endswith("(+3 more)")


def test_a_long_headline_is_cut_at_a_word(source: Source) -> None:
    long_title = "Government announces " + "a very detailed revision of petroleum prices " * 4
    pairs = [(make_match(), make_article(source, title=long_title))]
    subject = digest_subject(pairs, NOW)

    assert len(subject) <= 80
    assert subject.endswith("…")
    assert not subject[:-1].endswith(" "), "cut at a word boundary, not mid-word"


def test_an_empty_digest_still_has_a_subject() -> None:
    assert digest_subject([], NOW)


# -- rendering ---------------------------------------------------------------


@pytest.fixture
def fact() -> ExtractedFact:
    return ExtractedFact(
        id=1,
        article_id=42,
        commodity="petrol",
        direction=Direction.UP,
        magnitude=Decimal("2"),
        unit="PKR_per_litre",
        previous_value=Decimal("251.50"),
        new_value=Decimal("253.50"),
        evidence="The government has increased the price of petrol by Rs2 per litre.",
    )


def _finding(headline: str = "Opened a second line at Pezu", assessed: bool = False):
    from types import SimpleNamespace

    return SimpleNamespace(
        company=SimpleNamespace(name="Lucky Cement"),
        headline=headline,
        kind=SimpleNamespace(value="expansion"),
        verification=SimpleNamespace(value="assessed" if assessed else "reported"),
        evidence="our second line at Pezu is now running",
        post=SimpleNamespace(
            url="https://www.instagram.com/p/C9abcDEF12/",
            profile=SimpleNamespace(platform=SimpleNamespace(value="instagram")),
        ),
    )


def test_a_digest_carries_what_competitors_said_after_the_news(
    user: User, source: Source
) -> None:
    pairs = [(make_match(), make_article(source))]
    _, html, text, _ = render_digest(user, pairs, [_finding(assessed=True)])

    for body in (html, text):
        assert "Lucky Cement" in body and "Opened a second line at Pezu" in body
        assert "instagram" in body
        assert "https://www.instagram.com/p/C9abcDEF12/" in body
        # Said beside the finding, not left to a footer: the reader must see
        # that this is the company's own claim, and that this one is our
        # reading of it rather than a quote.
        assert "not what anyone has confirmed" in body
        assert "our reading" in body
        assert body.index("Govt raises petrol price") < body.index("Opened a second line")


def test_a_digest_with_findings_but_no_news_still_has_a_subject(user: User) -> None:
    subject, html, text, _ = render_digest(user, [], [_finding(), _finding("Cut bag prices")])
    assert "2 things your competitors announced" in subject
    assert "Cut bag prices" in html and "Cut bag prices" in text


def test_a_digest_renders_both_bodies(user: User, source: Source, fact: ExtractedFact) -> None:
    pairs = [(make_match(), make_article(source, facts=[fact]))]
    subject, html, text, unsubscribe = render_digest(user, pairs)

    assert subject
    assert "<table" in html, "email HTML is tables, because Outlook uses Word to render"
    assert "Govt raises petrol price" in html
    assert "Govt raises petrol price" in text
    assert unsubscribe.startswith("http")


def test_a_digest_greets_the_reader_by_name(user: User, source: Source) -> None:
    _, html, text, _ = render_digest(user, [(make_match(), make_article(source))])
    assert "Imran" in html
    assert "Imran" in text


def test_an_email_never_contains_the_publishers_text(user: User, source: Source) -> None:
    """The rule does not stop applying because the page is an email. Only the
    headline, source, date, link and our own summary may appear."""
    body = "PARAGRAPH FROM THE ORIGINAL ARTICLE THAT MUST NEVER BE SENT"
    from app.models.content import ArticleContent

    article = make_article(source)
    # Whatever is attached to the article, rendering must not reach for it.
    article.content = ArticleContent(
        article_id=article.id, body=body, char_count=len(body), extracted_at=NOW
    )

    _, html, text, _ = render_digest(user, [(make_match(), article)])
    assert body not in html
    assert body not in text


def test_every_figure_in_an_email_carries_its_numbers(
    user: User, source: Source, fact: ExtractedFact
) -> None:
    _, html, text, _ = render_digest(user, [(make_match(), make_article(source, facts=[fact]))])
    for body in (html, text):
        assert "petrol" in body
        assert "253.50" in body


def test_an_immediate_alert_says_why_it_could_not_wait(
    user: User, source: Source, fact: ExtractedFact
) -> None:
    article = make_article(source, facts=[fact])
    _, html, text, _ = render_immediate(user, make_match(), article)

    assert "could not wait" in html.lower()
    assert "could not wait" in text.lower()


def test_an_immediate_alert_shows_the_evidence_for_its_figures(
    user: User, source: Source, fact: ExtractedFact
) -> None:
    """The reader's proof that we read the number rather than produced it."""
    _, _, text, _ = render_immediate(user, make_match(), make_article(source, facts=[fact]))
    assert "The government has increased the price of petrol" in text


def test_an_immediate_alert_offers_the_quieter_option(user: User, source: Source) -> None:
    """Somebody overwhelmed by alerts should turn immediate ones off, not
    unsubscribe entirely."""
    _, html, text, _ = render_immediate(user, make_match(), make_article(source))
    assert "turn immediate alerts off" in text
    assert "keep the daily digest" in html


def test_every_email_carries_an_unsubscribe_link(user: User, source: Source) -> None:
    for render in (
        lambda: render_digest(user, [(make_match(), make_article(source))]),
        lambda: render_immediate(user, make_match(), make_article(source)),
    ):
        _, html, text, unsubscribe = render()
        assert unsubscribe in html
        assert unsubscribe in text


def test_the_reason_appears_beside_every_article(user: User, source: Source) -> None:
    match = make_match(MatchReason.COMPANY, "Lucky Cement")
    _, html, text = render_digest(user, [(match, make_article(source))])[:3]
    assert "you track Lucky Cement" in html
    assert "you track Lucky Cement" in text


def test_urgent_items_are_separated_from_the_rest(user: User, source: Source) -> None:
    pairs = [
        (make_match(), make_article(source, article_id=1, urgency=Urgency.HIGH)),
        (make_match(), make_article(source, article_id=2, urgency=Urgency.LOW,
                                    title="A quieter development in the cement sector")),
    ]
    _, html, text, _ = render_digest(user, pairs)

    assert "Needs attention" in html
    assert "NEEDS ATTENTION" in text
    assert "Also today" in html


def test_a_digest_with_nothing_urgent_says_so(user: User, source: Source) -> None:
    pairs = [(make_match(), make_article(source, urgency=Urgency.LOW))]
    _, html, text, _ = render_digest(user, pairs)
    assert "Nothing urgent" in text
    assert "Nothing urgent" in html


def test_an_urdu_headline_is_marked_right_to_left(user: User, source: Source) -> None:
    article = make_article(
        source,
        title="حکومت کا پیٹرولیم مصنوعات کی نئی قیمتوں کا اعلان",
        language=Language.URDU,
    )
    _, html, _, _ = render_digest(user, [(make_match(), article)])
    assert 'dir="rtl"' in html


def test_a_translated_headline_is_shown_in_english(user: User, source: Source) -> None:
    article = make_article(
        source,
        title="حکومت کا پیٹرولیم مصنوعات کی نئی قیمتوں کا اعلان",
        language=Language.URDU,
        title_translated="Government announces new petroleum prices",
    )
    _, html, text, _ = render_digest(user, [(make_match(), article)])

    assert "Government announces new petroleum prices" in html
    assert "Government announces new petroleum prices" in text


def test_an_email_has_a_preheader_so_the_inbox_shows_something_useful(
    user: User, source: Source
) -> None:
    """Without one the reader sees the first words of the markup beside the
    subject line."""
    _, html, _, _ = render_digest(user, [(make_match(), make_article(source))])
    assert "mso-hide:all" in html


# -- the unsubscribe pages ---------------------------------------------------


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return TestClient(app, follow_redirects=False)


def test_an_unusable_unsubscribe_link_explains_itself(client) -> None:
    response = client.get("/unsubscribe?t=rubbish")
    assert response.status_code == 200
    assert "did not work" in response.text


def test_the_unsubscribe_page_is_not_indexed(client) -> None:
    assert 'name="robots" content="noindex, nofollow"' in client.get("/unsubscribe?t=x").text


def test_one_click_unsubscribe_refuses_an_unusable_token(client) -> None:
    response = client.post("/unsubscribe?t=rubbish", headers={"accept": "*/*"})
    assert response.status_code == 400


def test_an_expired_preferences_link_says_so(client) -> None:
    assert "expired" in client.get("/settings/email?t=rubbish").text

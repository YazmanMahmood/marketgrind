"""Competitor intelligence, and the two rules that keep it honest.

The brief is blunt about the failure mode: do not invent competitors, do not
fabricate revenue, market share, pricing or activity, distinguish verified
facts from assessments, and show "data unavailable" rather than guessing. A
competitor profile with invented detail is worse than an empty one, because it
is the kind of wrong somebody acts on.

So these tests are almost entirely about refusal:

- a name the model proposes is a *question*, and must not count as a company
  the user watches until a person says so;
- a claim about what a company did must have a sentence from a real article
  behind it, and anything else is dropped before it is stored.

The second is tested the way `test_fact_verification.py` tests figures: by
handing the parser a reply whose quoted evidence is not in the article and
checking it comes back empty.
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.competitors import discovery, timeline
from app.models.content import Article
from app.models.enums import (
    AnalysisStatus,
    BusinessType,
    CompanyRelationship,
    DevelopmentKind,
    ExtractionStatus,
    Language,
    TranslationStatus,
    Urgency,
    Verification,
    WatchStatus,
)
from app.models.user import BusinessProfile, TrackedCompany, User

NOW = dt.datetime.now(dt.UTC)

ARTICLE_BODY = (
    "Lucky Cement said on Monday it would commission a new production line at "
    "its Pezu plant in Khyber Pakhtunkhwa by the end of next year. The company "
    "put the cost of the expansion at Rs 42 billion. A spokesperson said the "
    "line would add 3.1 million tonnes of annual capacity. Separately, the "
    "company confirmed it had appointed a new chief financial officer."
)


@pytest.fixture
def user() -> User:
    person = User(id=7, email="a@b.pk", full_name="Imran", password_hash="x")
    person.profile = BusinessProfile(
        id=1, user_id=7, industry="construction", business_type=BusinessType.SMALL,
        primary_city="Lahore", description="Precast concrete panels.",
        main_materials="Cement, steel.",
    )
    return person


def make_article() -> Article:
    return Article(
        id=42, source_id=1, url="https://example.invalid/a", url_canonical="c",
        url_hash="h", title="Lucky Cement to add a line at Pezu", title_key="k",
        published_at=NOW, fetched_at=NOW, original_language=Language.ENGLISH,
        translation_status=TranslationStatus.NOT_NEEDED,
        analysis_status=AnalysisStatus.DONE, analysis_attempts=1,
        body_status=ExtractionStatus.DONE, urgency=Urgency.MEDIUM,
    )


# -- a suggestion is a question, not a competitor ----------------------------


def test_a_suggested_company_is_not_one_the_user_watches() -> None:
    """The whole resolution of "suggest competitors" versus "do not invent
    competitors". Until a person answers, the name counts for nothing."""
    suggested = TrackedCompany(
        user_id=7, name="Maple Leaf Cement", normalized_name="maple leaf cement",
        status=WatchStatus.SUGGESTED, enabled=True,
    )
    confirmed = TrackedCompany(
        user_id=7, name="Lucky Cement", normalized_name="lucky cement",
        status=WatchStatus.CONFIRMED, enabled=True,
    )

    assert not suggested.is_watched
    assert confirmed.is_watched


def test_a_rejected_name_stays_rejected() -> None:
    """Kept rather than deleted, so it is never proposed again. Asking twice
    is how a feature teaches people to ignore it."""
    company = TrackedCompany(
        user_id=7, name="Somebody Else", normalized_name="somebody else",
        status=WatchStatus.SUGGESTED,
    )

    class FakeDb:
        def commit(self):
            pass

    discovery.decide(FakeDb(), company, confirmed=False)
    assert company.status == WatchStatus.REJECTED
    assert company.decided_at is not None
    assert not company.is_watched


def test_suggestions_parse_into_names_and_reasons() -> None:
    payload = {
        "suggestions": [
            {"name": "Maple Leaf Cement", "sector": "cement",
             "relationship": "competitor", "reason": "Cement producer in Punjab."},
            {"name": "Attock Cement", "sector": "cement",
             "relationship": "competitor", "reason": "Cement producer in Sindh."},
        ]
    }
    out = discovery.parse(payload)
    assert [item.name for item in out] == ["Maple Leaf Cement", "Attock Cement"]
    assert out[0].relationship == CompanyRelationship.COMPETITOR
    assert "Punjab" in out[0].reason


def test_placeholder_names_are_dropped() -> None:
    """The model filling a required field rather than answering it."""
    payload = {"suggestions": [
        {"name": "N/A"}, {"name": "unknown"}, {"name": "Example"},
        {"name": "ab"}, {"name": ""}, {"name": "Lucky Cement"},
    ]}
    assert [item.name for item in discovery.parse(payload)] == ["Lucky Cement"]


def test_a_malformed_reply_produces_no_suggestions_rather_than_an_error() -> None:
    """This runs on somebody's onboarding page."""
    for payload in (None, {}, {"suggestions": None}, {"suggestions": ["a string"]},
                    {"wrong_key": []}):
        assert discovery.parse(payload) == []


def test_an_unknown_relationship_falls_back_rather_than_raising() -> None:
    out = discovery.parse({"suggestions": [{"name": "Lucky Cement",
                                            "relationship": "frenemy"}]})
    assert out[0].relationship == CompanyRelationship.COMPETITOR


def test_the_profile_sent_for_discovery_leaves_the_money_out(user: User) -> None:
    """The context assembly layer supplies what a task needs and nothing more.
    Who a competitor might be does not depend on what this business turns over,
    so the figure is not sent."""
    from decimal import Decimal

    user.profile.monthly_revenue_pkr = Decimal("12000000")
    user.profile.borrowings_pkr = Decimal("9000000")
    brief = discovery._profile_brief(user)

    assert "construction" in brief.lower()
    assert "Lahore" in brief
    assert "12000000" not in brief
    assert "9000000" not in brief


def test_discovery_copes_with_a_business_that_told_us_nothing() -> None:
    assert "No business profile" in discovery._profile_brief(
        User(id=1, email="x@y.pk", full_name="X", password_hash="x")
    )


# -- a claim needs a sentence from the article -------------------------------


def test_a_development_is_kept_when_its_evidence_is_in_the_article() -> None:
    payload = {"developments": [{
        "kind": "expansion",
        "headline": "Commissioning a new line at Pezu",
        "evidence": "The company put the cost of the expansion at Rs 42 billion.",
        "location": "Khyber Pakhtunkhwa",
        "amount": 42, "amount_unit": "billion PKR",
        "verification": "reported",
    }]}
    out = timeline.parse(payload, ARTICLE_BODY)

    assert len(out) == 1
    assert out[0].kind == DevelopmentKind.EXPANSION
    assert out[0].amount == 42
    assert out[0].verification == Verification.REPORTED


def test_a_development_whose_evidence_is_not_in_the_article_is_dropped() -> None:
    """The guarantee this feature lives by, and the same one
    tests/test_fact_verification.py gives for figures.

    A competitor credited with a contract it never won, under a source link
    that does not say so, is the worst thing this product could publish.
    """
    payload = {"developments": [{
        "kind": "project",
        "headline": "Won a Rs 9 billion motorway contract",
        "evidence": "Lucky Cement was awarded the M-6 motorway contract in November.",
        "verification": "reported",
    }]}
    assert timeline.parse(payload, ARTICLE_BODY) == []


def test_evidence_matching_tolerates_spacing_and_case() -> None:
    """The model reproduces whitespace loosely. A strict match would discard
    honest evidence, which would be its own kind of wrong."""
    payload = {"developments": [{
        "kind": "hiring",
        "headline": "Appointed a new chief financial officer",
        "evidence": "  Separately,   the company CONFIRMED it had appointed a new "
                    "chief financial officer.  ",
        "verification": "reported",
    }]}
    assert len(timeline.parse(payload, ARTICLE_BODY)) == 1


def test_a_development_with_no_evidence_at_all_is_dropped() -> None:
    payload = {"developments": [
        {"kind": "expansion", "headline": "Expanding in KP", "evidence": ""},
        {"kind": "expansion", "headline": "Expanding in KP", "evidence": "Too short."},
    ]}
    assert timeline.parse(payload, ARTICLE_BODY) == []


def test_an_assessment_is_stored_as_an_assessment() -> None:
    """Reading something from an article is allowed. Passing it off as what
    the article said is not, so the label survives to the interface."""
    payload = {"developments": [{
        "kind": "expansion",
        "headline": "Capacity growth suggests confidence in demand",
        "evidence": "A spokesperson said the line would add 3.1 million tonnes "
                    "of annual capacity.",
        "verification": "assessed",
    }]}
    out = timeline.parse(payload, ARTICLE_BODY)
    assert out[0].verification == Verification.ASSESSED


def test_a_figure_the_article_never_printed_is_not_stored() -> None:
    """Amount is only ever a number the article printed. A non-numeric or
    missing amount becomes nothing, never a guess."""
    payload = {"developments": [{
        "kind": "financial",
        "headline": "Expansion cost",
        "evidence": "The company put the cost of the expansion at Rs 42 billion.",
        "amount": "about forty billion",
    }]}
    out = timeline.parse(payload, ARTICLE_BODY)
    assert out[0].amount is None


def test_an_unknown_kind_falls_back_to_other() -> None:
    payload = {"developments": [{
        "kind": "hostile_takeover_rumour",
        "headline": "Something happened at the plant",
        "evidence": "The company put the cost of the expansion at Rs 42 billion.",
    }]}
    assert timeline.parse(payload, ARTICLE_BODY)[0].kind == DevelopmentKind.OTHER


def test_a_malformed_development_reply_is_empty_rather_than_an_error() -> None:
    for payload in (None, {}, {"developments": None}, {"developments": ["x"]}):
        assert timeline.parse(payload, ARTICLE_BODY) == []


def test_with_no_article_text_nothing_can_be_verified_so_nothing_is_dropped() -> None:
    """A deliberate seam. When we have no body to check against -- which the
    extractor avoids by only ever sending articles with one -- the evidence
    rule cannot be applied, and the caller is responsible for not getting
    there. Recorded as a test so the seam is visible rather than discovered.
    """
    payload = {"developments": [{
        "kind": "project", "headline": "Won a contract",
        "evidence": "A sentence from nowhere in particular at all.",
    }]}
    assert len(timeline.parse(payload, None)) == 1


# -- the schema is the guarantee ---------------------------------------------


def test_a_development_cannot_exist_without_an_article() -> None:
    """Not a convention. `article_id` is NOT NULL, so a claim about a company
    with no source behind it cannot be written to the database at all."""
    from app.models.user import CompanyDevelopment

    column = CompanyDevelopment.__table__.c.article_id
    assert not column.nullable
    assert column.foreign_keys


def test_the_timeline_excludes_companies_nobody_confirmed() -> None:
    """A suggestion must not start accumulating a timeline -- that would be
    the product asserting the very thing it is asking about."""
    import inspect

    source = inspect.getsource(timeline.watched_companies)
    assert "WatchStatus.CONFIRMED" in source


def test_storing_developments_counts_what_was_actually_stored() -> None:
    """An INSERT ... ON CONFLICT DO NOTHING can report a rowcount of -1 for
    "unknown". In a real run that turned three stored developments into a
    reported count of minus three. The insert now returns ids, and those are
    counted, which cannot be ambiguous.
    """
    class Result:
        """One id came back, meaning one row was inserted."""

        def all(self):
            return [(1,)]

    class FakeDb:
        def __init__(self):
            self.executed = 0

        def execute(self, statement):
            self.executed += 1
            return Result()

    company = TrackedCompany(id=1, user_id=7, name="Attock Refinery",
                             normalized_name="attock refinery")
    article = make_article()
    developments = [
        timeline.Development(kind=DevelopmentKind.PARTNERSHIP, headline="Signed an agreement",
                             evidence="A sentence long enough to pass validation here."),
        timeline.Development(kind=DevelopmentKind.PROJECT, headline="Started a project",
                             evidence="Another sentence long enough to pass validation."),
    ]

    db = FakeDb()
    written = timeline.store(db, company, article, developments)

    assert written == 2, "the count must match what was inserted"
    assert written >= 0, "a store count can never be negative"
    assert db.executed == 2


def test_mentions_are_counted_rather_than_read_from_a_stale_cache() -> None:
    """`tracked_companies.mention_count` was added as a cache and nothing ever
    filled it, so the competitors page showed every company as having zero
    mentions for ever. A number that is always zero reads as "never in the
    news", which is a stronger and wronger claim than "not counted".

    The company below carries a stale 99 on that column. What comes back must
    be the counted figure, not the cache.
    """
    company = TrackedCompany(
        id=1, user_id=7, name="Attock Refinery", normalized_name="attock refinery",
        status=WatchStatus.CONFIRMED, mention_count=99,
    )

    class Rows:
        def __init__(self, rows):
            self.rows = rows

        def all(self):
            return self.rows

        def __iter__(self):
            return iter(self.rows)

    class FakeDb:
        """Answers the three queries summary_rows makes, in order."""

        def __init__(self):
            self.calls = 0

        def scalars(self, statement):
            self.calls += 1
            # First: the companies. Later: the developments to find the latest.
            return Rows([company] if self.calls == 1 else [])

        def execute(self, statement):
            self.calls += 1
            # Development counts, then the live mention counts.
            if self.calls == 2:
                return Rows([])
            return Rows([("attock refinery", 4)])

    user = User(id=7, email="a@b.pk", full_name="Imran", password_hash="x")
    rows = timeline.summary_rows(FakeDb(), user)

    assert len(rows) == 1
    assert rows[0].mentions == 4, "the counted figure, not the stale 99"
    assert rows[0].mentions != company.mention_count

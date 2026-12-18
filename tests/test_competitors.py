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
    CompanyVerification,
    AnalysisStatus,
    BusinessType,
    CompanyRelationship,
    CompetitorScale,
    CompetitorType,
    EvidenceLevel,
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


# -- a website given by hand ---------------------------------------------------


class _Db:
    def commit(self):
        self.committed = True


def _given_by_hand(**extra) -> TrackedCompany:
    return TrackedCompany(
        user_id=7, name="Lucky Cement", normalized_name="lucky cement",
        status=WatchStatus.CONFIRMED, enabled=True, **extra,
    )


def test_a_website_given_by_hand_is_stored_with_a_scheme_and_left_for_the_check() -> None:
    """The person types "lucky-cement.com"; the row gets a URL the collector
    can fetch, and the weekly check decides whether the page names them."""
    company = _given_by_hand(verification_status=CompanyVerification.NAME_MISSING, verification_note="old")
    db = _Db()

    site = discovery.set_website(db, company, "lucky-cement.com")

    assert site == "https://lucky-cement.com"
    assert company.website == "https://lucky-cement.com"
    assert company.verification_status == CompanyVerification.UNCHECKED
    assert company.verification_note is None
    assert db.committed


def test_an_empty_website_clears_what_was_there() -> None:
    company = _given_by_hand(website="https://old.example")
    discovery.set_website(_Db(), company, "   ")
    assert company.website is None


def test_a_website_that_cannot_be_an_address_is_refused_rather_than_stored() -> None:
    company = _given_by_hand()
    with pytest.raises(ValueError):
        discovery.set_website(_Db(), company, "not a website")
    assert company.website is None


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

    user.profile.monthly_revenue = Decimal("12000000")
    user.profile.borrowings = Decimal("9000000")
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


# -- evidence: Groq classifies what we have seen, it does not invent ---------


class FakeCandidate:
    """A company our own articles named, as candidates.from_corpus returns it."""

    def __init__(self, name: str, article_id: int = 42):
        self.name = name
        self.normalized_name = name.lower()
        self.mentions = 3
        self.industries = {"cement", "construction"}
        self.article_id = article_id
        self.article_title = "Cement makers raise prices across Punjab"
        self.article_url = "https://example.invalid/a"
        self.source_name = "Business Recorder"


def test_a_classified_candidate_carries_the_article_that_named_it() -> None:
    """The brief's rule made structural: Groq is the analysis engine, not the
    source of truth. On this path it is handed companies our own pipeline
    extracted and asked only to judge them."""
    pool = [FakeCandidate("Lucky Cement"), FakeCandidate("Maple Leaf Cement", 43)]
    payload = {
        "matches": [
            {"index": 1, "type": "direct", "relationship": "competitor",
             "confidence": 0.82, "reason": "Cement producer in the same market."},
        ]
    }
    out = discovery.parse_matches(payload, pool)

    assert len(out) == 1
    assert out[0].name == "Lucky Cement"
    assert out[0].is_evidenced
    assert out[0].evidence_level == EvidenceLevel.OBSERVED
    assert out[0].article_id == 42
    assert out[0].competitor_type == CompetitorType.DIRECT
    assert out[0].confidence == 0.82


def test_an_index_outside_the_list_is_dropped() -> None:
    """The guarantee of the classify path. The model answers with numbers, so
    a company it invented has no number and cannot reach a user — a stronger
    protection than instructing it not to invent one."""
    pool = [FakeCandidate("Lucky Cement")]
    payload = {"matches": [
        {"index": 9, "type": "direct"},
        {"index": 0, "type": "direct"},
        {"index": -1, "type": "direct"},
        {"index": "two", "type": "direct"},
        {"index": None},
    ]}
    assert discovery.parse_matches(payload, pool) == []


def test_the_same_candidate_twice_is_counted_once() -> None:
    pool = [FakeCandidate("Lucky Cement")]
    payload = {"matches": [{"index": 1, "type": "direct"}, {"index": 1, "type": "indirect"}]}
    assert len(discovery.parse_matches(payload, pool)) == 1


def test_confidence_is_clamped_to_a_fraction() -> None:
    """It is a match score. A model returning 95 means 0.95 or means nothing;
    either way it must not reach the database as 95."""
    pool = [FakeCandidate("Lucky Cement")]
    for raw, expected in ((1.4, 1.0), (-2, 0.0), ("high", None), (0.5, 0.5)):
        out = discovery.parse_matches(
            {"matches": [{"index": 1, "confidence": raw}]}, pool
        )
        assert out[0].confidence == expected, raw


def test_a_name_from_the_models_memory_is_marked_unverified() -> None:
    """The fallback path, used only when our register has nothing. It is
    allowed, and it is labelled."""
    out = discovery.parse(
        {"suggestions": [{"name": "Pak Precast Ltd", "sector": "cement",
                          "type": "direct", "reason": "Precast producer."}]}
    )
    assert len(out) == 1
    assert not out[0].is_evidenced
    assert out[0].evidence_level == EvidenceLevel.UNVERIFIED
    assert out[0].article_id is None
    assert out[0].competitor_type == CompetitorType.DIRECT


def test_evidenced_suggestions_sort_above_unverified_ones() -> None:
    """A reader working down the list should meet what we can show a source
    for before what we cannot."""
    evidenced = discovery.Suggestion(
        name="Lucky Cement", evidence_level=EvidenceLevel.OBSERVED, confidence=0.3
    )
    guessed = discovery.Suggestion(
        name="Pak Precast", evidence_level=EvidenceLevel.UNVERIFIED, confidence=0.9
    )
    ordered = sorted(
        [guessed, evidenced],
        key=lambda item: (not item.is_evidenced, -(item.confidence or 0)),
    )
    assert ordered[0].name == "Lucky Cement", "a cited name outranks a confident guess"


def test_an_unknown_competitor_type_falls_back_rather_than_raising() -> None:
    pool = [FakeCandidate("Lucky Cement")]
    out = discovery.parse_matches({"matches": [{"index": 1, "type": "frenemy"}]}, pool)
    assert out[0].competitor_type == CompetitorType.UNKNOWN


def test_a_malformed_classification_reply_is_empty_rather_than_an_error() -> None:
    pool = [FakeCandidate("Lucky Cement")]
    for payload in (None, {}, {"matches": None}, {"matches": ["x"]}, {"wrong": []}):
        assert discovery.parse_matches(payload, pool) == []


def test_a_weakly_matched_candidate_is_not_offered() -> None:
    """Industry labels are per-article, so a PSX round-up naming cement and
    banking firms together offered Meezan Bank to a precast concrete maker.
    The model rated it 0.5 against 0.9 for a cement producer; trusting that
    rating keeps the weakness off the page.
    """
    assert discovery.MIN_CONFIDENCE > 0.5, (
        "the threshold has to exclude the 0.5 the model gave an unrelated bank"
    )

    strong = discovery.Suggestion(name="Fauji Cement", confidence=0.9,
                                  evidence_level=EvidenceLevel.OBSERVED)
    weak = discovery.Suggestion(name="Meezan Bank", confidence=0.5,
                                evidence_level=EvidenceLevel.OBSERVED)
    unrated = discovery.Suggestion(name="Shell Pakistan", confidence=None,
                                   evidence_level=EvidenceLevel.UNVERIFIED)

    kept = [
        item for item in (strong, weak, unrated)
        if item.confidence is None or item.confidence >= discovery.MIN_CONFIDENCE
    ]
    assert [item.name for item in kept] == ["Fauji Cement", "Shell Pakistan"], (
        "unrated candidates are kept — there is nothing to judge them by"
    )

# -- how far back, in what order, and why it is empty ------------------------


def test_the_default_window_is_three_months() -> None:
    """A competitor's moves are not news the way a fuel revision is. A plant
    announced in September still shapes what they are doing in December, and
    a month-long window on a watchlist of six shows an empty page far more
    often than it shows anything."""
    from app.competitors.timeline import DEFAULT_WINDOW_DAYS, WINDOW_CHOICES

    assert DEFAULT_WINDOW_DAYS == 90
    assert DEFAULT_WINDOW_DAYS in WINDOW_CHOICES


def test_an_arbitrary_window_is_clamped_rather_than_obeyed() -> None:
    """`days` reaches a date comparison. An unbounded number from a query
    string is a table scan somebody typed by accident -- and a stale bookmark
    should still show a page rather than a 422."""
    from app.competitors.timeline import DEFAULT_WINDOW_DAYS, window_for

    assert window_for(90) == 90, "an offered choice is honoured"
    assert window_for(99_999_999) == DEFAULT_WINDOW_DAYS
    assert window_for(-1) == DEFAULT_WINDOW_DAYS
    assert window_for(None) == DEFAULT_WINDOW_DAYS, "omitted means the default"


def test_every_offered_window_is_one_the_server_accepts() -> None:
    """The client renders exactly these, so a choice the server would reject
    cannot be offered. The list travels with the response for that reason."""
    from app.competitors.timeline import DEFAULT_WINDOW_DAYS, WINDOW_CHOICES

    assert sorted(WINDOW_CHOICES) == list(WINDOW_CHOICES), "shown in order"
    assert all(isinstance(choice, int) and choice > 0 for choice in WINDOW_CHOICES)
    assert DEFAULT_WINDOW_DAYS in WINDOW_CHOICES


def test_sorting_oldest_first_reverses_the_same_query() -> None:
    """Catching up on a competitor you have just started watching reads
    forwards; checking the week reads back. One query, two orders -- not two
    different sets of rows, and the window is applied either way."""
    from sqlalchemy.dialects import postgresql

    from app.competitors import timeline

    class Capture:
        def __init__(self) -> None:
            self.statement = None

        def execute(self, statement):
            self.capture = statement
            self.statement = statement

            class Result:
                def all(self):
                    return []

            return Result()

    class Reader:
        id = 7

    def compiled(oldest_first: bool) -> str:
        db = Capture()
        timeline.recent_for_user(db, Reader(), oldest_first=oldest_first)
        return str(db.statement.compile(dialect=postgresql.dialect())).upper()

    newest, oldest = compiled(False), compiled(True)

    assert "ORDER BY" in newest and "DESC" in newest.split("ORDER BY")[1]
    assert "DESC" not in oldest.split("ORDER BY")[1]
    # Same filter either way: the order changes, the window does not.
    for sql in (newest, oldest):
        assert "OCCURRED_ON >=" in sql.replace("  ", " ")

# -- the website that makes the rest of it possible --------------------------


def test_a_suggested_company_can_carry_a_homepage() -> None:
    """Without one, a freshly confirmed watchlist is a dead end.

    Newsroom collection needs a site to find a press feed on, and social
    discovery only records an account the company's own site links to. Six
    confirmed competitors with no website between them produce six panels
    all saying "we have no website for them" -- which is true, and is the
    product failing rather than reporting.
    """
    from app.competitors.discovery import parse

    out = parse(
        {
            "suggestions": [
                {
                    "name": "TCS Express",
                    "sector": "Logistics",
                    "relationship": "competitor",
                    "reason": "A courier operating nationwide.",
                    "website": "tcs.com.pk",
                }
            ]
        }
    )

    assert len(out) == 1
    assert out[0].website == "tcs.com.pk"


def test_a_website_is_a_lead_and_is_checked_for_shape_only() -> None:
    """Whether the domain is really theirs is settled by fetching it, which
    is what reads it. The job here is to throw out what cannot be a URL --
    not to pretend we can tell a real site from a convincing guess."""
    from app.competitors.discovery import _plausible_site

    assert _plausible_site("tcs.com.pk") == "https://tcs.com.pk"
    assert _plausible_site("https://leopardscourier.com") == "https://leopardscourier.com"

    # Not URLs at all. A model that was not confident returns "", and the
    # prompt tells it that is the right answer.
    assert _plausible_site("") is None
    assert _plausible_site(None) is None
    assert _plausible_site("a plausible sounding company") is None
    assert _plausible_site("nodot") is None


def test_the_prompt_tells_the_model_not_to_invent_a_domain() -> None:
    """A guessed domain costs a fetch and teaches us nothing. The instruction
    is worth pinning because the failure it prevents is invisible: a wrong
    site produces an empty panel that looks exactly like a right one with
    nothing on it."""
    from app.competitors.discovery import PROPOSE_TASK

    assert "website" in PROPOSE_TASK
    assert "invent" in PROPOSE_TASK.lower()

# -- who a small business actually competes with -----------------------------


def test_a_suggestion_says_whether_it_is_a_rival_or_a_landmark() -> None:
    """The distinction the list was missing.

    A six-van courier working three cities was handed TCS, DHL and Pakistan
    Post. Every name correct, none of them a company that business wins or
    loses work against, and all of them names they already knew. The
    existing `competitor_type` could not express it: it says *how* a company
    competes and is silent on whether the reader is in the same fight.
    """
    from app.competitors.discovery import parse
    from app.models.enums import CompetitorScale

    out = parse(
        {
            "suggestions": [
                {
                    "name": "Lahore Cargo Movers",
                    "sector": "Logistics",
                    "relationship": "competitor",
                    "scale": "peer",
                    "reason": "City operator on the same lanes.",
                },
                {
                    "name": "Pakistan Post",
                    "sector": "Logistics",
                    "relationship": "competitor",
                    "scale": "major",
                    "reason": "National carrier.",
                },
            ]
        }
    )

    by_name = {item.name: item for item in out}
    assert by_name["Lahore Cargo Movers"].scale is CompetitorScale.PEER
    assert by_name["Pakistan Post"].scale is CompetitorScale.MAJOR


def test_an_unclassified_suggestion_is_not_guessed_either_way() -> None:
    """Defaulting to "peer" would put market leaders back in the list this
    field exists to keep them out of; defaulting to "major" would bury a
    real rival. Neither beats admitting the model did not say."""
    from app.competitors.discovery import parse
    from app.models.enums import CompetitorScale

    out = parse(
        {
            "suggestions": [
                {"name": "Mystery Co", "relationship": "competitor", "reason": "x"}
            ]
        }
    )

    assert out[0].scale is CompetitorScale.UNKNOWN


def test_the_model_is_told_the_size_and_the_cities() -> None:
    """Both were missing, and their absence was the whole problem: asked to
    name logistics companies in Pakistan with no sense of scale, the only
    correct answer is the national carriers."""
    from app.competitors.discovery import _profile_brief
    from app.models.enums import BusinessSize
    from app.models.user import BusinessProfile, User, UserCity

    user = User(email="a@b.com", full_name="A")
    user.id = 1
    user.profile = BusinessProfile(
        industry="logistics", primary_city="Lahore", size=BusinessSize.MICRO
    )
    user.cities = [UserCity(user_id=1, city="Lahore"), UserCity(user_id=1, city="peshawar")]

    brief = _profile_brief(user)

    assert "under 10 people" in brief, "headcount, not a label a model must guess at"
    assert "Lahore" in brief and "Peshawar" in brief


def test_the_industrys_own_questions_are_sent_too() -> None:
    """For a haulier, fleet size and routes are most of the answer to who
    they compete with: three vans on one lane and two hundred prime movers
    nationwide are not in the same market, whatever the sector label says.
    Collected at onboarding and never sent."""
    from app.competitors.discovery import _profile_brief
    from app.models.user import BusinessProfile, User

    user = User(email="a@b.com", full_name="A")
    user.id = 1
    user.cities = []
    user.profile = BusinessProfile(
        industry="logistics",
        operations={"ops_fleet_size": "6 vans", "ops_routes": "Lahore-Islamabad"},
    )

    brief = _profile_brief(user)

    assert "6 vans" in brief
    assert "Lahore-Islamabad" in brief


def test_the_prompt_caps_how_many_giants_may_come_back() -> None:
    """Listing the famous companies in a sector is a failure even though
    every name is correct: the reader knows them, cannot act on them, and
    learns nothing from being told."""
    from app.competitors.discovery import PROPOSE_TASK

    assert "peer" in PROPOSE_TASK and "major" in PROPOSE_TASK
    assert "at most three" in PROPOSE_TASK.lower()



# -- an article is read once --------------------------------------------------


def _sql(statement) -> str:
    from sqlalchemy.dialects import postgresql

    return str(statement.compile(dialect=postgresql.dialect()))


class _Rows:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows

    def first(self):
        return self.rows[0] if self.rows else None

    def __iter__(self):
        return iter(self.rows)


class ExtractionDb:
    """Answers run_extraction's queries by the table each one reads, and
    counts what it is asked to remember."""

    def __init__(self, company, article, body, read_before=False):
        self.company = company
        self.article = article
        self.body = body
        self.read_before = read_before
        self.reads_recorded = 0
        self.commits = 0

    def scalars(self, statement):
        sql = _sql(statement)
        if "FROM tracked_companies" in sql:
            return _Rows([self.company])
        if "FROM company_developments" in sql:
            return _Rows([])
        raise AssertionError(sql)

    def scalar(self, statement):
        sql = _sql(statement)
        assert "FROM company_article_reads" in sql, sql
        return self.article.id if self.read_before else None

    def execute(self, statement):
        sql = _sql(statement)
        if "INSERT INTO company_article_reads" in sql:
            self.reads_recorded += 1
            return _Rows([])
        if "FROM articles" in sql:
            return _Rows([(self.article, self.company.normalized_name, self.body)])
        raise AssertionError(sql)

    def add_all(self, rows):
        return None

    def commit(self):
        self.commits += 1


def _watched() -> TrackedCompany:
    return TrackedCompany(
        id=1, user_id=7, name="Lucky Cement", normalized_name="lucky cement",
        status=WatchStatus.CONFIRMED, enabled=True,
    )


def test_an_article_read_before_is_not_sent_to_the_model_again(monkeypatch) -> None:
    """Only a development row used to count as "already read", so an article
    that named a company and said nothing went back to the model on every
    pass. The reads table is checked before the call is made."""
    db = ExtractionDb(_watched(), make_article(), ARTICLE_BODY, read_before=True)

    def never(*args, **kwargs):
        raise AssertionError("the model must not be asked about this article twice")

    monkeypatch.setattr(timeline, "extract", never)

    assert timeline.run_extraction(db) == 0
    assert db.reads_recorded == 0


def test_an_article_that_said_nothing_is_still_remembered_as_read(monkeypatch) -> None:
    db = ExtractionDb(_watched(), make_article(), ARTICLE_BODY)
    monkeypatch.setattr(timeline, "extract", lambda *a, **k: [])

    timeline.run_extraction(db)

    assert db.reads_recorded == 1
    assert db.commits == 1


def test_a_call_the_model_did_not_answer_leaves_the_article_unread(monkeypatch) -> None:
    """A rate-limited minute must not retire an article for good."""
    db = ExtractionDb(_watched(), make_article(), ARTICLE_BODY)
    monkeypatch.setattr(timeline, "extract", lambda *a, **k: None)

    timeline.run_extraction(db)

    assert db.reads_recorded == 0
    assert db.commits == 1, "the failed call's log rows are still committed"


def test_a_failed_extraction_is_told_apart_from_an_empty_one() -> None:
    class FakeResult:
        def __init__(self, ok, data=None):
            self.ok = ok
            self.data = data

        def log_rows(self, article_id=None):
            return []

    class FakeClient:
        def __init__(self, result):
            self.result = result

        def complete(self, **kwargs):
            return self.result

    class Db:
        def add_all(self, rows):
            return None

    company = _watched()
    article = make_article()

    failed = timeline.extract(Db(), company, article, ARTICLE_BODY, client=FakeClient(FakeResult(ok=False)))
    assert failed is None

    quiet = timeline.extract(
        Db(), company, article, ARTICLE_BODY,
        client=FakeClient(FakeResult(ok=True, data={"developments": []})),
    )
    assert quiet == []


def test_the_reads_table_is_written_with_valid_postgres() -> None:
    db = ExtractionDb(_watched(), make_article(), ARTICLE_BODY)
    timeline.mark_read(db, _watched(), make_article())
    assert db.reads_recorded == 1


# -- why nothing yet ------------------------------------------------------------


def test_why_nothing_yet_counts_articles_by_normalised_name() -> None:
    """It compared `lower(name)` with normalised names, which differ for any
    name with punctuation or a suffix, so the count was always zero and a
    reader with a hundred articles naming their competitor was told we had
    collected nothing about them."""
    company = TrackedCompany(
        id=1, user_id=7, name="Lucky Cement Ltd.", normalized_name="lucky cement",
        status=WatchStatus.CONFIRMED,
    )

    class Db:
        def __init__(self):
            self.statements = []

        def scalars(self, statement):
            return _Rows([company])

        def scalar(self, statement):
            self.statements.append(_sql(statement))
            return 3

    db = Db()
    user = User(id=7, email="a@b.pk", full_name="Imran", password_hash="x")
    message = timeline.why_nothing_yet(db, user, days=90)

    sql = db.statements[0]
    assert "article_companies.normalized_name IN" in sql
    assert "lower(" not in sql
    assert message.startswith("3 article(s) name them")


# -- the companies a reader typed -------------------------------------------


def _reader() -> User:
    return User(id=7, email="a@b.pk", full_name="Imran", password_hash="x")


class _NamedDb:
    """Enough of a session for `classify_named`: the rows it would select,
    and a record of whether it committed."""

    def __init__(self, rows):
        self.rows = rows
        self.committed = 0
        self.logged = 0

    def scalars(self, statement):
        return list(self.rows)

    def add_all(self, rows):
        self.logged += len(rows)

    def commit(self):
        self.committed += 1


class _NamedClient:
    def __init__(self, data=None, ok=True, forbid=False):
        self.data, self.ok, self.forbid = data, ok, forbid
        self.asked = 0

    def complete(self, **kwargs):
        if self.forbid:
            raise AssertionError("no model call was expected")
        self.asked += 1

        class R:
            ok = self.ok
            data = self.data
            error = None if self.ok else "the provider refused"

            def log_rows(self, article_id=None):
                return []

        return R()


def _typed(name, psx=None, sector=None):
    from app.models.enums import WatchStatus

    return TrackedCompany(
        id=hash(name) % 1000, user_id=7, name=name, normalized_name=name.lower(),
        psx_symbol=psx, sector=sector, status=WatchStatus.CONFIRMED, enabled=True,
        scale=CompetitorScale.UNKNOWN, competitor_type=CompetitorType.UNKNOWN,
    )


def test_a_listed_company_is_a_market_leader_without_asking() -> None:
    """A stock exchange symbol settles it: a listed group is nobody's peer."""
    rows = [_typed("Nishat Mills", psx="NML"), _typed("Gul Ahmed", psx="GATM")]
    db = _NamedDb(rows)
    changed = discovery.classify_named(db, _reader(), client=_NamedClient(forbid=True))
    assert changed == 2
    assert all(row.scale is CompetitorScale.MAJOR for row in rows)
    assert db.committed == 1


def test_the_rest_are_described_by_the_model_and_only_once_each() -> None:
    rows = [_typed("Nishat Mills", psx="NML"), _typed("Chenab Weaving"), _typed("Sapphire")]
    client = _NamedClient(
        data={"matches": [
            {"index": 1, "scale": "peer", "type": "direct", "sector": "weaving"},
            {"index": 1, "scale": "major"},               # a repeat is ignored
            {"index": 2, "scale": "major", "type": "frenemy", "sector": ""},
            {"index": 9, "scale": "peer"},                # off the list
        ]}
    )
    changed = discovery.classify_named(_NamedDb(rows), _reader(), client=client)

    assert client.asked == 1
    assert changed == 3
    assert rows[0].scale is CompetitorScale.MAJOR            # by rule
    assert rows[1].scale is CompetitorScale.PEER
    assert rows[1].competitor_type is CompetitorType.DIRECT
    assert rows[1].sector == "weaving"
    assert rows[2].scale is CompetitorScale.MAJOR
    assert rows[2].competitor_type is CompetitorType.UNKNOWN  # "frenemy" is not a type


def test_a_failed_or_empty_reply_leaves_the_typed_names_alone() -> None:
    rows = [_typed("Chenab Weaving")]
    changed = discovery.classify_named(_NamedDb(rows), _reader(), client=_NamedClient(ok=False))
    assert changed == 0
    assert rows[0].scale is CompetitorScale.UNKNOWN
    changed = discovery.classify_named(_NamedDb(rows), _reader(), client=_NamedClient(data={"matches": "no"}))
    assert changed == 0


def test_nothing_to_classify_asks_nothing() -> None:
    assert discovery.classify_named(_NamedDb([]), _reader(), client=_NamedClient(forbid=True)) == 0


def test_only_a_dismissal_can_be_undone() -> None:
    """Undo puts "Not a competitor" back as a suggestion. A confirmation is
    not undoable from here: it has already re-matched the reader's feed."""
    from app.competitors import discovery
    from app.models.enums import WatchStatus

    company = _given_by_hand()
    company.status = WatchStatus.REJECTED
    assert discovery.undo_dismissal(_Db(), company) is True
    assert company.status is WatchStatus.SUGGESTED and company.decided_at is None

    confirmed = _given_by_hand()
    assert discovery.undo_dismissal(_Db(), confirmed) is False
    assert confirmed.status is WatchStatus.CONFIRMED

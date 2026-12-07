"""The assistant, and the two things it must never do.

A chat box is the easiest surface in this product to break the rules on. It
invites a general-knowledge answer, and a general-knowledge answer about
Pakistani fuel prices looks exactly like a real one — same tone, same
confidence, same plausible figure, no source. So most of this file is about
refusal and about scope.

**Tenant isolation.** The brief's section 11: different companies must never
see one another's data, enforced in the backend rather than the frontend. The
assistant is where that would hurt most, because the leak would arrive as
prose rather than as a row. Here it is enforced in `retrieve`, which filters
every query by the asking user's id — and the test below compiles those
queries and checks the filter is in each one, because a prompt cannot stop a
model using context it was handed.

**Grounding.** The context goes in the request; nothing else does. A question
with no rows behind it is refused before a call is made.
"""

from __future__ import annotations

import datetime as dt

import pytest
from sqlalchemy.dialects import postgresql

from app.business import assistant
from app.models.content import Article
from app.models.enums import (
    AnalysisStatus,
    Confidence,
    Language,
    MatchReason,
    Topic,
    TranslationStatus,
    Urgency,
)
from app.models.impact import ImpactEstimate
from app.models.matching import Match
from app.models.user import BusinessProfile, TrackedCompany, User

NOW = dt.datetime.now(dt.UTC)


@pytest.fixture
def user() -> User:
    person = User(id=7, email="imran@hussaintraders.pk", full_name="Imran", password_hash="x")
    person.profile = BusinessProfile(
        id=1, user_id=7, industry="construction", primary_city="Lahore",
        description="Precast concrete panels.", main_materials="Cement, steel, diesel.",
    )
    return person


def make_article(article_id: int = 1, title: str = "Petrol up Rs2 per litre") -> Article:
    return Article(
        id=article_id, source_id=1, url=f"https://x.invalid/{article_id}",
        url_canonical="c", url_hash=f"h{article_id}", title=title, title_key="k",
        published_at=NOW, fetched_at=NOW, original_language=Language.ENGLISH,
        translation_status=TranslationStatus.NOT_NEEDED,
        analysis_status=AnalysisStatus.DONE, analysis_attempts=1,
        topic=Topic.FUEL, urgency=Urgency.HIGH,
        summary="The government raised petrol by Rs2 a litre.",
    )


def make_context(user: User, alerts: int = 2) -> assistant.Context:
    context = assistant.Context(user_id=user.id, profile_text="Industry: Construction")
    context.alerts = [
        (index, make_article(index, f"Story {index}"),
         Match(id=index, user_id=user.id, article_id=index, reason=MatchReason.TOPIC,
               matched_value="fuel", matched_at=NOW))
        for index in range(1, alerts + 1)
    ]
    return context


# -- tenant isolation --------------------------------------------------------


class RecordingSession:
    """Compiles each query instead of running it, and keeps the SQL."""

    def __init__(self) -> None:
        self.statements: list[str] = []

    def _record(self, statement):
        self.statements.append(str(statement.compile(dialect=postgresql.dialect())))

        class Result:
            def all(self_inner):
                return []

        return Result()

    def execute(self, statement):
        return self._record(statement)

    def scalars(self, statement):
        return self._record(statement)


def test_every_retrieval_query_is_filtered_by_the_asking_user(user: User) -> None:
    """Section 11, enforced where it has to be.

    A leak here would arrive as prose rather than as a row, which makes it
    both more damaging and harder to notice. There is no wording that stops a
    model using context it was handed, so the only place to stop it is before
    the context is assembled.
    """
    db = RecordingSession()
    assistant.retrieve(db, user)

    assert len(db.statements) == 3, "alerts, estimates and developments"
    for sql in db.statements:
        lowered = sql.lower()
        assert "user_id" in lowered, f"a query with no tenant filter: {sql}"


def test_retrieval_queries_are_valid_postgres(user: User) -> None:
    """Compiling is most of the test, but not all of it.

    `desc(col.nullslast())` compiles happily and produces `NULLS LAST DESC`,
    which Postgres rejects. It shipped once in app/users/feed.py and 500'd the
    dashboard, and I wrote it again here — the first version of this test
    compiled the query and only checked the tenant filter, so it passed over a
    query that could not run.
    """
    db = RecordingSession()
    assistant.retrieve(db, user)

    assert db.statements
    for sql in db.statements:
        upper = sql.upper()
        assert "SELECT" in upper
        assert "NULLS LAST DESC" not in upper, sql
        assert "NULLS FIRST DESC" not in upper, sql
        assert "NULLS LAST ASC" not in upper, sql


def test_the_context_carries_the_user_it_was_built_for(user: User) -> None:
    context = assistant.retrieve(RecordingSession(), user)
    assert context.user_id == user.id


# -- grounding ---------------------------------------------------------------


def test_a_question_with_nothing_behind_it_is_refused_before_a_call(user: User) -> None:
    """No rows means no answer. Asking the model to improvise is how a chat
    box starts inventing Pakistani fuel prices."""

    class EmptyDb(RecordingSession):
        pass

    answer = assistant.ask(EmptyDb(), user, "What are my biggest risks?")
    assert not answer.ok
    assert "nothing to work from" in answer.error


def test_a_question_that_is_not_a_question_is_refused(user: User) -> None:
    answer = assistant.ask(RecordingSession(), user, "  ?  ")
    assert not answer.ok
    assert "Ask a question" in answer.error


def test_the_prompt_contains_only_retrieved_material(user: User) -> None:
    """What goes into the request is the context and the question. If a fact
    is not in there, the model has no honest way to produce it."""
    context = make_context(user)
    prompt = context.as_prompt()

    assert "Industry: Construction" in prompt
    assert "[1]" in prompt and "[2]" in prompt
    assert "Story 1" in prompt


def test_estimates_are_presented_as_the_applications_arithmetic(user: User) -> None:
    """The model may quote a figure it is given. It may not produce one, and
    the context says which these are."""
    context = make_context(user)
    context.estimates = [(
        make_article(1),
        ImpactEstimate(
            user_id=7, article_id=1, topic=Topic.FUEL, estimated=True,
            impact_low_amount=6200, impact_high_amount=9600, confidence=Confidence.MEDIUM,
        ),
    )]
    prompt = context.as_prompt()

    assert "calculated by the application, not by you" in prompt
    assert "Rs 6,200" in prompt and "Rs 9,600" in prompt


def test_an_unpriced_estimate_says_why_rather_than_being_left_out(user: User) -> None:
    """The reason is more useful to the assistant than silence: it can say
    "we cannot price that because you have not told us X"."""
    context = make_context(user)
    context.estimates = [(
        make_article(1),
        ImpactEstimate(
            user_id=7, article_id=1, topic=Topic.FUEL, estimated=False,
            unestimable_reason="We need to know what share of your costs goes on fuel.",
        ),
    )]
    assert "not priced" in context.as_prompt()


# -- citations ---------------------------------------------------------------


def test_citations_resolve_to_the_alerts_they_name(user: User) -> None:
    context = make_context(user, alerts=3)
    answer = assistant.parse(
        {"answer": "Diesel is up [1] and the rupee moved [3].", "used": [1, 3],
         "confident": True},
        context,
    )
    assert answer.ok
    assert answer.used == [1, 3]
    assert [index for index, _ in answer.sources] == [1, 3]


def test_a_citation_the_model_invented_is_dropped(user: User) -> None:
    """[9] when two alerts were supplied. The marker stays in the text, which
    is honest about what happened; the page has nothing to link it to."""
    context = make_context(user, alerts=2)
    answer = assistant.parse(
        {"answer": "See [9].", "used": [9], "confident": True}, context
    )
    assert answer.used == []
    assert answer.sources == []
    assert answer.ok, "a bad citation does not invalidate the answer"


def test_a_reply_with_no_answer_is_an_error_not_an_empty_bubble(user: User) -> None:
    for payload in (None, {}, {"answer": ""}, {"answer": "   "}, {"used": [1]}):
        assert not assistant.parse(payload, make_context(user)).ok


def test_low_confidence_survives_to_the_answer(user: User) -> None:
    answer = assistant.parse(
        {"answer": "Not much to go on.", "used": [], "confident": False},
        make_context(user),
    )
    assert answer.ok
    assert not answer.confident


def test_rubbish_in_the_citation_list_does_not_raise(user: User) -> None:
    answer = assistant.parse(
        {"answer": "An answer.", "used": ["one", None, 1.5, 1], "confident": True},
        make_context(user, alerts=2),
    )
    assert answer.used == [1]


# -- the suggested questions are answerable ----------------------------------


def test_the_suggested_questions_match_what_we_actually_hold() -> None:
    """Offering "what is my market share" would be advertising a capability
    this product does not have. Each suggestion maps to rows we store."""
    joined = " ".join(assistant.SUGGESTED_QUESTIONS).lower()
    for answerable in ("risk", "fuel", "cost", "watch"):
        assert answerable in joined
    for unanswerable in ("market share", "valuation", "revenue forecast"):
        assert unanswerable not in joined


def test_a_saving_is_described_to_the_model_smallest_first(user: User) -> None:
    """A saving is a negative band, so dropping the sign reverses its ends.
    The assistant repeated "Rs 3,800 to Rs 2,400" to a real user because the
    context handed it the ends in stored order.

    This is the third rendering of the same band to have the bug, which is why
    the ordering now lives in one function rather than in each caller.
    """
    context = make_context(user)
    context.estimates = [(
        make_article(1),
        ImpactEstimate(
            user_id=7, article_id=1, topic=Topic.FUEL, estimated=True,
            impact_low_amount=-3802, impact_high_amount=-2444, confidence=Confidence.LOW,
        ),
    )]
    prompt = context.as_prompt()

    assert "saves roughly Rs 2,444 to Rs 3,802" in prompt
    assert "Rs 3,802 to Rs 2,444" not in prompt

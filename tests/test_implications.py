"""The reading under a story -- "why it matters to you" -- held to its rules.

No number survives that is not among the stored facts. Two readers in one
segment cost one call and share one row. The prompt carries the kind of
business and nothing that identifies one. A story with nothing to say
yields nothing, and is not asked about again.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from types import SimpleNamespace

from app.analysis import implications as imp
from app.models.content import Article, ExtractedFact, Story
from app.models.enums import BusinessType, Direction
from app.models.user import BusinessProfile, User


def _fact(id: int, **overrides) -> ExtractedFact:
    base = dict(
        id=id, article_id=1, commodity="diesel", direction=Direction.UP,
        magnitude=Decimal("7.50"), unit="PKR_per_litre",
        previous_value=Decimal("290.00"), new_value=Decimal("297.50"),
        evidence="OGRA raised diesel by Rs7.50 to Rs297.50 per litre from December 16.",
        effective_date=dt.date(2026, 12, 16),
    )
    base.update(overrides)
    return ExtractedFact(**base)


FACTS = [_fact(11), _fact(12, commodity="petrol", magnitude=Decimal("3"), previous_value=None, new_value=None, evidence="Petrol went up by Rs3.")]


def _segment() -> imp.Segment:
    return imp.Segment(industry="logistics", business_type="small_business", country="PK")


# -- no new figure -------------------------------------------------------------------------


def test_a_sentence_with_a_number_not_in_the_facts_is_dropped() -> None:
    reading = imp.parse(
        {
            "why_it_matters": "Diesel is up Rs7.50 a litre, which lands on every delivery. "
                              "That is about 4% on a typical route cost.",
            "what_to_watch": "Whether OGRA moves again on January 1.",
            "suggested_actions": ["Re-quote routes priced before December 16.", "Expect a 12% rise in bills."],
            "basis": [11, 99],
            "confidence": "high",
        },
        FACTS,
    )
    assert reading.why_it_matters == "Diesel is up Rs7.50 a litre, which lands on every delivery."
    assert reading.what_to_watch == "", "January 1 is a date the facts do not carry"
    assert reading.suggested_actions == ["Re-quote routes priced before December 16."]
    assert reading.basis == [11], "99 is not one of this article's facts"
    assert reading.confidence == "high"


def test_figures_the_facts_carry_may_be_repeated_in_any_spelling() -> None:
    reading = imp.parse(
        {"why_it_matters": "From 290 to 297.5 per litre, a rise of 7.5; the 16th is when it bites."},
        FACTS,
    )
    assert reading.why_it_matters.startswith("From 290 to 297.5")


def test_a_reading_whose_only_sentence_had_a_new_number_is_empty() -> None:
    reading = imp.parse({"why_it_matters": "Costs will rise by roughly 5%."}, FACTS)
    assert reading.empty and reading.suggested_actions == []


def test_an_empty_answer_is_an_empty_reading_not_an_error() -> None:
    assert imp.parse({"why_it_matters": ""}, FACTS).empty
    assert imp.parse(None, FACTS).empty
    assert imp.parse({"suggested_actions": ["do things"]}, FACTS).empty, "no why, no reading"


def test_figures_are_read_with_their_separators() -> None:
    assert imp.figures_in("Rs18,700 per maund, up 2.5%") == {"18700", "2.5"}


# -- the segment, and reuse --------------------------------------------------------------------


def test_the_segment_is_industry_type_and_country_and_nothing_else() -> None:
    a = BusinessProfile(user_id=1, industry="logistics", business_type=BusinessType.SMALL, country="PK",
                        primary_city="Lahore", description="Six vans", monthly_revenue=Decimal("5000000"))
    b = BusinessProfile(user_id=2, industry="logistics", business_type=BusinessType.SMALL, country="PK",
                        primary_city="Karachi", description="Two hundred trucks")
    c = BusinessProfile(user_id=3, industry="logistics", business_type=BusinessType.STARTUP, country="PK")

    assert imp.segment_of(a).key == imp.segment_of(b).key, "city, size and words do not split a segment"
    assert imp.segment_of(a).key != imp.segment_of(c).key
    assert imp.segment_of(None) is None
    assert imp.segment_of(BusinessProfile(user_id=4, industry="")) is None


class _PendingDb:
    """Answers `pending`'s two queries: the matches, then the rows done."""

    def __init__(self, matches, done=()) -> None:
        self.matches, self.done = matches, list(done)
        self.stories = {}

    def execute(self, stmt):
        text = str(stmt)
        rows = self.done if "article_implications" in text else self.matches
        return SimpleNamespace(all=lambda: rows)

    def get(self, model, story_id):
        return self.stories.setdefault(story_id, Story(id=story_id, title="t", title_key="t"))


def test_two_readers_in_one_segment_are_one_reading() -> None:
    db = _PendingDb(
        matches=[
            (5, "logistics", BusinessType.SMALL, "PK"),
            (5, "logistics", BusinessType.SMALL, "PK"),
            (5, "textile", BusinessType.SMALL, "PK"),
            (6, "logistics", BusinessType.SMALL, "PK"),
        ]
    )
    owed = imp.pending(db, limit=10)
    assert [(story.id, seg.industry) for story, seg in owed] == [
        (5, "logistics"), (5, "textile"), (6, "logistics"),
    ]


def test_a_story_already_read_for_a_segment_is_not_read_again() -> None:
    seg = _segment()
    db = _PendingDb(
        matches=[(5, "logistics", BusinessType.SMALL, "PK")],
        done=[(5, seg.key)],
    )
    assert imp.pending(db, limit=10) == []


# -- the prompt carries nothing of the reader's ---------------------------------------------------


def test_the_prompt_names_the_kind_of_business_and_no_business() -> None:
    article = Article(
        id=1, source_id=1, url="https://x", url_canonical="https://x", url_hash="h",
        title="OGRA raises diesel price", summary="Diesel up Rs7.50.",
    )
    prompt = imp.build_prompt(_segment(), article, FACTS)

    assert "Logistics" in prompt and "small business" in prompt and "PK" in prompt
    assert "[11]" in prompt and "297.5" in prompt
    for forbidden in ("Saima", "owner@", "Lahore", "Six vans", "5000000", "revenue", "Rs 5"):
        assert forbidden not in prompt, forbidden


def test_the_task_forbids_numbers_of_the_models_own() -> None:
    assert "Never write a number that is not among the figures given" in imp.TASK
    assert '{"why_it_matters": ""}' in imp.TASK


# -- generating, storing, reading back ---------------------------------------------------------------


class ScriptedClient:
    def __init__(self, *replies) -> None:
        self.replies = list(replies)
        self.calls = 0

    def complete(self, **kwargs):
        self.calls += 1
        return SimpleNamespace(ok=True, data=self.replies.pop(0), model="groq-test", log_rows=lambda *a, **k: [])


class _GenDb:
    def __init__(self, article, facts) -> None:
        self.article, self.facts = article, facts
        self.added: list = []

    def get(self, model, id):
        return self.article

    def scalars(self, stmt):
        return iter(self.facts)

    def add(self, row) -> None:
        self.added.append(row)

    def add_all(self, rows) -> None:
        return None

    def flush(self) -> None:
        return None


def _article() -> Article:
    return Article(
        id=1, source_id=1, url="https://x", url_canonical="https://x", url_hash="h",
        title="OGRA raises diesel price", summary="Diesel up Rs7.50.", story_id=5,
    )


def test_a_reading_is_stored_against_the_story_and_the_segment() -> None:
    db = _GenDb(_article(), FACTS)
    story = Story(id=5, title="t", title_key="t", lead_article_id=1)
    client = ScriptedClient({
        "why_it_matters": "Diesel is the largest running cost of a delivery fleet.",
        "what_to_watch": "A further OGRA notice.",
        "suggested_actions": ["Re-quote standing routes."],
        "basis": [11], "confidence": "medium",
    })

    row = imp.generate(db, story, _segment(), client)

    assert row is not None and db.added == [row]
    assert row.story_id == 5 and row.segment_key == _segment().key
    assert row.why_it_matters.startswith("Diesel is the largest")
    assert row.suggested_actions == ["Re-quote standing routes."] and row.basis == [11]
    assert row.model == "groq-test" and client.calls == 1


def test_nothing_to_say_is_stored_as_nothing_and_shown_as_nothing() -> None:
    db = _GenDb(_article(), FACTS)
    story = Story(id=5, title="t", title_key="t", lead_article_id=1)

    row = imp.generate(db, story, _segment(), ScriptedClient({"why_it_matters": ""}))

    assert row is not None and row.why_it_matters is None, "stored, so it is not asked again"

    class _Lookup:
        def scalars(self, stmt):
            return SimpleNamespace(first=lambda: row)

    user = User(id=1, email="o@x", full_name="O", password_hash="x")
    user.profile = BusinessProfile(user_id=1, industry="logistics", business_type=BusinessType.SMALL, country="PK")
    assert imp.for_user(_Lookup(), user, _article()) is None


def test_the_api_shape_carries_the_label() -> None:
    from app.api.v1 import serialise

    row = SimpleNamespace(
        why_it_matters="Diesel is the largest running cost.", what_to_watch=None,
        suggested_actions=["Re-quote."], basis=[11], confidence="medium",
    )
    out = serialise.implication(row)
    assert out.label == "our reading, not a fact"
    assert out.why_it_matters == "Diesel is the largest running cost." and out.basis == [11]
    assert serialise.implication(SimpleNamespace(why_it_matters=None)) is None


def test_the_pass_is_on_the_schedule_after_matching() -> None:
    from app import worker

    scheduler = worker.build_scheduler()
    ids = [job.id for job in scheduler.get_jobs()]
    assert "implications" in ids

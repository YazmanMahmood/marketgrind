"""Reading a competitor's own posts, and what stops that going wrong.

The failure this module exists to prevent is specific and quiet: a finding
that reads perfectly, sits under a link to a real post, and says something
that post does not say. It looks checked, which is worse than looking empty.

So most of what follows is about `parse` refusing things. The model is asked
for the words it read a finding from, and anything whose words are not in the
post it names is dropped before it can reach the database.
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.models.enums import DevelopmentKind, Verification
from app.social import analyse


class FakeProfile:
    def __init__(self, platform="youtube"):
        self.platform = type("P", (), {"value": platform})()


class FakePost:
    """A collected post with no database behind it."""

    def __init__(self, id=1, title="", body="", published_at=None, platform="youtube"):
        self.id = id
        self.title = title
        self.body = body
        self.published_at = published_at or dt.datetime(2026, 11, 4, tzinfo=dt.UTC)
        self.profile = FakeProfile(platform)


ANNOUNCEMENT = FakePost(
    id=11,
    title="Lucky Cement commissions second line at Pezu",
    body=(
        "The new line adds 1.2 million tonnes of annual capacity at our Pezu "
        "plant. Commercial production begins in January."
    ),
)
ADVERT = FakePost(
    id=12,
    title="Build strong. Build with Lucky.",
    body="Available at your nearest dealer nationwide.",
)


def finding(**overrides):
    """One well-formed reply item, with the evidence actually in post 1."""
    base = {
        "post": 1,
        "kind": "expansion",
        "headline": "Second production line commissioned at Pezu",
        "evidence": "The new line adds 1.2 million tonnes of annual capacity",
        "location": "Pezu",
        "verification": "reported",
    }
    base.update(overrides)
    return base


# -- the evidence check ------------------------------------------------------


def test_a_finding_whose_words_are_in_the_post_is_kept() -> None:
    out = analyse.parse({"findings": [finding()]}, [ANNOUNCEMENT, ADVERT])

    assert len(out) == 1
    assert out[0].post is ANNOUNCEMENT
    assert out[0].kind is DevelopmentKind.EXPANSION
    assert out[0].verification is Verification.REPORTED
    assert out[0].location == "Pezu"


def test_a_finding_the_model_composed_is_dropped() -> None:
    """The whole point. Fluent, plausible, and not in the post."""
    out = analyse.parse(
        {"findings": [finding(evidence="Lucky Cement is expanding aggressively")]},
        [ANNOUNCEMENT, ADVERT],
    )
    assert out == []


def test_evidence_from_a_different_post_in_the_batch_is_dropped() -> None:
    """The reason posts are checked individually rather than as one blob.

    Reading the batch together is what lets the model see a campaign across
    several uploads. If the evidence check pooled the text, that same grouping
    would let it attribute one post's words to another post's link -- which is
    exactly the quiet, checked-looking error the check exists to stop.
    """
    out = analyse.parse(
        {"findings": [finding(post=2, evidence="The new line adds 1.2 million tonnes")]},
        [ANNOUNCEMENT, ADVERT],
    )
    assert out == []


def test_evidence_may_be_quoted_from_the_title_as_well_as_the_body() -> None:
    """A YouTube upload puts the announcement in the title often enough."""
    out = analyse.parse(
        {"findings": [finding(evidence="commissions second line at Pezu")]},
        [ANNOUNCEMENT],
    )
    assert len(out) == 1


def test_loose_spacing_and_case_do_not_lose_honest_evidence() -> None:
    """Models reproduce whitespace and capitals carelessly.

    A strict match would throw away a correct quotation, which would push the
    product toward loosening the check itself -- the one thing it must not do.
    """
    out = analyse.parse(
        {"findings": [finding(evidence="  THE NEW   line ADDS 1.2 million tonnes  ")]},
        [ANNOUNCEMENT],
    )
    assert len(out) == 1


def test_evidence_beyond_the_truncation_point_is_not_demanded() -> None:
    """The model is shown a truncated body, so it must be judged on that.

    If the prompt cut the post at MAX_POST_CHARS but the check ran against the
    full text, nothing would break. The reverse -- checking against less than
    the model was shown -- would reject honest quotations, so the two read the
    same function and this pins that together.
    """
    tail = "the plant at Hub will follow in March"
    long_post = FakePost(
        id=13,
        title="Capacity update",
        body=("filler. " * 400) + tail,
    )
    shown = analyse._post_text(long_post)

    assert tail not in shown, "the fixture must actually be long enough to cut"
    out = analyse.parse(
        {"findings": [finding(evidence=tail, headline="Hub plant follows in March")]},
        [long_post],
    )
    assert out == []


# -- the rest of the validation ---------------------------------------------


def test_a_finding_naming_a_post_that_was_not_sent_is_dropped() -> None:
    out = analyse.parse({"findings": [finding(post=9)]}, [ANNOUNCEMENT])
    assert out == []


@pytest.mark.parametrize("number", [None, "", "first", 0, -1, 1.5, 2.9, True, [1]])
def test_an_unusable_post_number_is_dropped_rather_than_guessed(number) -> None:
    """1.5 is the one that matters.

    Coercing it with `int()` gives 1, so a finding the model meant for some
    other post would be filed against post 1 and shown under its link. The
    evidence check does not catch that whenever two posts on one channel
    share a phrase, which they routinely do.
    """
    out = analyse.parse({"findings": [finding(post=number)]}, [ANNOUNCEMENT])
    assert out == []


def test_a_post_number_sent_as_a_string_is_still_read() -> None:
    """Models quote numbers in JSON often enough that refusing "1" would
    throw away correct findings for no gain."""
    out = analyse.parse({"findings": [finding(post="1")]}, [ANNOUNCEMENT])
    assert len(out) == 1


def test_a_kind_we_do_not_have_becomes_other_rather_than_failing() -> None:
    out = analyse.parse({"findings": [finding(kind="rebranding")]}, [ANNOUNCEMENT])
    assert len(out) == 1
    assert out[0].kind is DevelopmentKind.OTHER


def test_an_unreadable_verification_is_treated_as_reported() -> None:
    out = analyse.parse({"findings": [finding(verification="certain")]}, [ANNOUNCEMENT])
    assert len(out) == 1
    assert out[0].verification is Verification.REPORTED


@pytest.mark.parametrize(
    "kind,expected",
    [("campaign", DevelopmentKind.CAMPAIGN), ("positioning", DevelopmentKind.POSITIONING)],
)
def test_the_two_kinds_added_for_social_parse(kind, expected) -> None:
    """A promotion and a stated change of audience are what a company says
    about itself that a newspaper rarely prints."""
    out = analyse.parse({"findings": [finding(kind=kind)]}, [ANNOUNCEMENT])
    assert len(out) == 1
    assert out[0].kind is expected


@pytest.mark.parametrize(
    "payload",
    [None, {}, [], "findings", {"findings": None}, {"findings": ["a string"]}],
)
def test_a_malformed_reply_yields_nothing_rather_than_raising(payload) -> None:
    assert analyse.parse(payload, [ANNOUNCEMENT]) == []


@pytest.mark.parametrize(
    "overrides",
    [{"headline": "Short"}, {"headline": ""}, {"evidence": "adds"}, {"evidence": ""}],
)
def test_a_finding_too_small_to_mean_anything_is_dropped(overrides) -> None:
    out = analyse.parse({"findings": [finding(**overrides)]}, [ANNOUNCEMENT])
    assert out == []


# -- what the model is shown -------------------------------------------------


def test_the_prompt_numbers_the_posts_it_asks_about() -> None:
    """The reply refers to posts by number, so the numbering is the contract."""
    company = type("C", (), {"name": "Lucky Cement"})()
    prompt = analyse._prompt(company, [ANNOUNCEMENT, ADVERT])

    assert "Lucky Cement" in prompt
    assert "--- Post 1 (youtube, 2026-11-04) ---" in prompt
    assert "--- Post 2 (youtube, 2026-11-04) ---" in prompt
    assert "commissions second line at Pezu" in prompt
    assert "Build strong" in prompt


def test_a_post_with_no_text_is_still_numbered() -> None:
    """Dropping it would shift every later post's number by one, and the
    model's answer would then name the wrong upload."""
    silent = FakePost(id=14, title="", body="")
    company = type("C", (), {"name": "Lucky Cement"})()
    prompt = analyse._prompt(company, [silent, ANNOUNCEMENT])

    assert "--- Post 1 " in prompt
    assert "(no text)" in prompt
    assert "--- Post 2 " in prompt


def test_nothing_is_asked_when_there_is_nothing_to_read() -> None:
    """No posts means no call. A request that can only answer "nothing" is
    still a request somebody pays for."""
    assert analyse.analyse(db=None, company=None, posts=[]) == []


# -- routing -----------------------------------------------------------------


def test_social_analysis_is_a_deep_task() -> None:
    """§8 assigns social media intelligence analysis to Gemini by name.

    It is the only social step that goes there. Reading a development out of
    a news report stays on Groq, because that is extraction and runs once per
    article; this one is judgement and runs once per competitor.
    """
    from app.analysis.llm import DEEP_TASKS

    assert "social_intelligence" in DEEP_TASKS
    assert "competitor_development" not in DEEP_TASKS


def test_the_task_prompt_offers_exactly_the_kinds_we_can_store() -> None:
    """A kind the prompt offers but the enum lacks silently becomes OTHER,
    and every campaign finding would file itself as miscellaneous."""
    offered = {
        word.strip()
        for word in analyse.TASK.split("kind must be one of:")[1]
        .split("\n\n")[0]
        .replace("\\", "")
        .split("|")
    }
    assert offered == {kind.value for kind in DevelopmentKind}


# -- a failed call is not an empty answer -------------------------------------


class FakeResult:
    def __init__(self, ok: bool, data: dict | None = None) -> None:
        self.ok = ok
        self.data = data

    def log_rows(self):
        return []


class FakeModel:
    def __init__(self, result: FakeResult) -> None:
        self.result = result

    def complete(self, **kwargs):
        return self.result


class FakeDb:
    def __init__(self) -> None:
        self.added: list = []
        self.commits = 0

    def add_all(self, rows) -> None:
        self.added.extend(rows)

    def commit(self) -> None:
        self.commits += 1


class FakeCompany:
    id = 1
    name = "Lucky Cement"


def _fresh_posts() -> list[FakePost]:
    posts = [
        FakePost(id=21, title="Second line at Pezu", body="The new line adds capacity."),
        FakePost(id=22, title="Build strong.", body="Available at your nearest dealer."),
    ]
    for post in posts:
        post.analysed_at = None
    return posts


def test_a_call_the_model_did_not_answer_is_told_apart_from_an_empty_one() -> None:
    """Both used to come back as []. Only one of them means the posts were
    read."""
    failed = analyse.analyse(FakeDb(), FakeCompany(), [ANNOUNCEMENT], client=FakeModel(FakeResult(ok=False)))
    assert failed is None

    quiet = analyse.analyse(
        FakeDb(), FakeCompany(), [ANNOUNCEMENT],
        client=FakeModel(FakeResult(ok=True, data={"findings": []})),
    )
    assert quiet == []


def test_posts_the_model_never_read_are_left_for_the_next_pass(monkeypatch) -> None:
    """One rate-limited call used to stamp every post as analysed, and a
    company's posts were lost for good. Unread posts stay unmarked."""
    posts = _fresh_posts()
    monkeypatch.setattr(analyse, "unanalysed", lambda db, company, limit=analyse.MAX_POSTS: posts)

    db = FakeDb()
    report = analyse.for_company(db, FakeCompany(), client=FakeModel(FakeResult(ok=False)))

    assert report.limitation, "a reader is told the model did not answer"
    assert report.posts_read == 0
    assert all(post.analysed_at is None for post in posts)
    assert db.commits == 1, "the failed call's log rows are still committed"


def test_posts_the_model_read_and_found_nothing_in_are_marked(monkeypatch) -> None:
    """The contrast: "nothing here" is an answer, and is not bought twice."""
    posts = _fresh_posts()
    monkeypatch.setattr(analyse, "unanalysed", lambda db, company, limit=analyse.MAX_POSTS: posts)

    report = analyse.for_company(
        FakeDb(), FakeCompany(), client=FakeModel(FakeResult(ok=True, data={"findings": []}))
    )

    assert report.limitation == ""
    assert report.posts_read == 2
    assert all(post.analysed_at is not None for post in posts)

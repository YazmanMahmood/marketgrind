"""Evaluating a venture, and refusing to invent the parts we cannot.

§3 asks for nine dimensions and, in the same breath, says not to invent
market sizes, financial projections or competitor information. We hold no
market sizes. So four or five of the nine are unanswerable from our corpus
almost every time, and the failure mode is not a crash or a refusal — it is
a fluent, confident paragraph that reads exactly like the dimensions we can
answer.

Most of what follows is therefore about `parse` demoting things. A finding
that claims to be answered and cites nothing becomes a gap, because an
answer with nothing behind it is precisely what a model produces when asked
a question its evidence cannot answer.
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.startup import evaluate as startup


def source(index: int, kind: str = "news", text: str = "Cement up 4%"):
    return startup.Source(
        index=index,
        kind=kind,
        text=text,
        article_id=index * 10,
        url=f"https://x.invalid/{index}",
        title=text,
        published_at=dt.datetime(2026, 11, 2, tzinfo=dt.UTC),
    )


def evidence(count: int = 3) -> startup.Evidence:
    return startup.Evidence(
        industry_slug="furniture",
        industry_label="Furniture and home furnishing",
        country_code="PK",
        country_name="Pakistan",
        sources=[source(i) for i in range(1, count + 1)],
        inputs=("timber", "foam", "fabric"),
    )


def section(**overrides):
    base = {
        "dimension": "trends",
        "answered": True,
        "finding": "Timber prices have risen twice since September.",
        "gap": "",
        "used": [1],
    }
    base.update(overrides)
    return base


# -- the rule the module exists for ------------------------------------------


def test_an_answer_with_no_citation_becomes_a_gap() -> None:
    """The failure this module was written to prevent.

    Asked for a market size with no market size in front of it, a model does
    not refuse — it writes a paragraph. Fluent, plausible, uncited, and
    indistinguishable from the dimensions we really can answer.
    """
    out = startup.parse(
        {
            "sections": [
                section(
                    dimension="market",
                    finding="The Pakistani furniture market is worth about $2bn "
                    "and growing at 8% a year.",
                    used=[],
                )
            ]
        },
        evidence(),
    )

    market = next(s for s in out.sections if s.dimension == "market")
    assert not market.answered
    assert market.finding == "", "the invented figure must not survive"
    assert market.gap, "and the reader has to be told why there is nothing"


def test_a_citation_to_a_source_that_was_never_sent_does_not_count() -> None:
    """Citing [9] when eight sources went out is a reference to nothing.

    Rendered naively it becomes a link to nowhere under a claim, which looks
    checked and is not — worse than an uncited claim, which at least looks
    like one.
    """
    out = startup.parse(
        {"sections": [section(used=[99])]},
        evidence(count=3),
    )

    trends = next(s for s in out.sections if s.dimension == "trends")
    assert not trends.answered
    assert trends.used == []


def test_a_real_citation_survives_and_carries_its_source() -> None:
    out = startup.parse({"sections": [section(used=[2])]}, evidence())

    trends = next(s for s in out.sections if s.dimension == "trends")
    assert trends.answered
    assert [item.index for item in trends.used] == [2]
    assert trends.used[0].url == "https://x.invalid/2"


def test_the_good_citations_are_kept_when_a_bad_one_rides_along() -> None:
    """Dropping the whole finding over one bad number would throw away a real
    answer; keeping the bad number would invent a source."""
    out = startup.parse({"sections": [section(used=[1, 99, 3])]}, evidence())

    trends = next(s for s in out.sections if s.dimension == "trends")
    assert trends.answered
    assert [item.index for item in trends.used] == [1, 3]


def test_the_same_source_cited_twice_is_listed_once() -> None:
    out = startup.parse({"sections": [section(used=[2, 2])]}, evidence())
    trends = next(s for s in out.sections if s.dimension == "trends")
    assert [item.index for item in trends.used] == [2]


@pytest.mark.parametrize("used", [["two"], [None], [1.5], [{}], "1"])
def test_an_unusable_citation_is_dropped_rather_than_guessed(used) -> None:
    out = startup.parse({"sections": [section(used=used)]}, evidence())
    trends = next(s for s in out.sections if s.dimension == "trends")
    assert not trends.answered


def test_an_empty_finding_marked_answered_is_still_a_gap() -> None:
    """"answered": true with nothing in it would render a blank row under a
    heading, which reads as a bug rather than as an absence."""
    out = startup.parse(
        {"sections": [section(finding="   ", used=[1])]}, evidence()
    )
    trends = next(s for s in out.sections if s.dimension == "trends")
    assert not trends.answered
    assert trends.gap


# -- nine sections, always ---------------------------------------------------


def test_every_dimension_comes_back_even_when_the_model_skips_it() -> None:
    """A page that silently drops the question it could not answer is a page
    that looks complete. The gaps are the deliverable, not the shortfall."""
    out = startup.parse({"sections": [section()]}, evidence())

    assert len(out.sections) == len(startup.DIMENSIONS)
    assert [s.dimension for s in out.sections] == [key for key, _ in startup.DIMENSIONS]
    assert out.answered_count == 1


@pytest.mark.parametrize(
    "payload", [None, {}, [], "sections", {"sections": None}, {"sections": [1, 2]}]
)
def test_a_malformed_reply_yields_nine_gaps_rather_than_raising(payload) -> None:
    out = startup.parse(payload, evidence())
    assert len(out.sections) == len(startup.DIMENSIONS)
    assert out.answered_count == 0
    assert all(s.gap for s in out.sections), "every gap must say something"


def test_a_dimension_we_do_not_have_is_ignored() -> None:
    """A tenth heading invented by the model would be a section of the page
    nobody designed and nothing validates."""
    out = startup.parse(
        {"sections": [section(dimension="valuation"), section()]}, evidence()
    )
    assert len(out.sections) == len(startup.DIMENSIONS)
    assert all(s.dimension in startup.DIMENSION_KEYS for s in out.sections)


def test_the_first_answer_for_a_dimension_wins() -> None:
    """Two sections for one dimension would otherwise render twice."""
    out = startup.parse(
        {
            "sections": [
                section(finding="First reading of the trend.", used=[1]),
                section(finding="Second, contradicting it.", used=[2]),
            ]
        },
        evidence(),
    )
    trends = [s for s in out.sections if s.dimension == "trends"]
    assert len(trends) == 1
    assert trends[0].finding.startswith("First")


def test_every_default_gap_names_what_it_would_take() -> None:
    """"We could not answer this" nine times reads as a broken page. Naming
    what each one actually needs reads as an honest one, and most of them
    name something the reader can act on."""
    for key, _ in startup.DIMENSIONS:
        gap = startup._default_gap(key)
        assert len(gap) > 40, key
        assert gap != startup._default_gap("__unknown__"), key


# -- what the model is shown -------------------------------------------------


def test_the_evidence_is_numbered_so_a_citation_is_unambiguous() -> None:
    prompt = evidence().as_prompt("A furniture marketplace for Lahore")

    assert "A furniture marketplace for Lahore" in prompt
    assert "[1]" in prompt and "[3]" in prompt
    assert "Furniture and home furnishing in Pakistan" in prompt


def test_the_catalogue_is_given_as_context_and_not_as_a_market_claim() -> None:
    """What a trade buys is our own table, not something a source reported.

    Numbering it would make it citable, and a founder would then see "your
    competitors buy timber [4]" with a link to a list we wrote ourselves.
    """
    prompt = evidence().as_prompt("An idea")

    assert "timber" in prompt
    assert "not a market claim" in prompt
    assert "[4]" not in prompt, "the catalogue must not be citable"


def test_an_empty_corpus_says_so_in_the_prompt() -> None:
    prompt = startup.Evidence(
        industry_label="Furniture", country_name="Pakistan"
    ).as_prompt("An idea")
    assert "NO EVIDENCE" in prompt


def test_the_task_forbids_the_figures_we_do_not_hold() -> None:
    """The prompt cannot enforce this — `parse` does — but a model told what
    the check will reject does better work, and a prompt that quietly lost
    this instruction would leave only the demotion to catch it."""
    lowered = startup.TASK.lower()
    for banned in ("market size", "valuation", "funding", "customer count"):
        assert banned in lowered


def test_the_task_offers_exactly_the_dimensions_we_can_store() -> None:
    """A dimension the prompt offers but `DIMENSIONS` lacks is dropped by
    `parse` without a word, and that section of the answer is paid for and
    thrown away."""
    offered = {
        word.strip()
        for word in startup.TASK.split("Dimensions, by key:")[1]
        .split("\n\n")[0]
        .replace("\\", "")
        .split("|")
    }
    assert offered == set(startup.DIMENSION_KEYS)


# -- routing -----------------------------------------------------------------


def test_startup_evaluation_is_a_deep_task() -> None:
    """Judgement over assembled evidence, once per idea. §8's list."""
    from app.analysis.llm import DEEP_TASKS

    assert "startup_evaluation" in DEEP_TASKS


class EmptyDatabase:
    """A session that holds nothing. Enough to prove what happens when the
    corpus is empty, which is the state every new deployment starts in."""

    class _Result:
        def all(self):
            return []

        def scalars(self):
            return self

        def first(self):
            return None

        def __iter__(self):
            return iter(())

    def execute(self, *_args, **_kwargs):
        return self._Result()

    def scalars(self, *_args, **_kwargs):
        return self._Result()


def test_nothing_is_asked_when_there_is_nothing_to_reason_from() -> None:
    """A request that can only answer "we know nothing" nine times is still a
    request somebody pays for.

    It is also the state every new deployment is in before the collector has
    run, so this is the first thing a founder would see rather than an edge
    case.
    """

    class Boom:
        def complete(self, **kwargs):  # pragma: no cover - must not be reached
            raise AssertionError("the model was called with no evidence")

    user = type("U", (), {"id": 7})()
    result = startup.evaluate(
        db=EmptyDatabase(),
        user=user,
        idea="A furniture marketplace",
        industry_slug="furniture",
        country_code="PK",
        client=Boom(),
    )

    assert result.answered_count == 0
    assert result.limitation
    assert len(result.sections) == len(startup.DIMENSIONS)

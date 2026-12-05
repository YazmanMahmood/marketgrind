"""Tests for the prompts and for Urdu translation.

The prompt tests exist because the vocabulary lists in the prompt are
generated from the enums. If that generation ever breaks, the model starts
returning topics the database rejects, and the symptom appears a long way from
the cause.
"""

from __future__ import annotations

from types import SimpleNamespace

from app.analysis.prompts import (
    MAX_BODY_CHARS,
    TRANSLATION_SYSTEM_PROMPT,
    build_system_prompt,
    build_translation_prompt,
    build_user_prompt,
)
from app.analysis.translate import translate
from app.models.enums import Language, Topic, Urgency
from tests.test_groq_client import _response, make_client

# -- the prompt --------------------------------------------------------------


def test_every_topic_is_offered_to_the_model() -> None:
    """Generated from the enum, so a topic added in enums.py cannot be left
    out of the prompt by accident."""
    prompt = build_system_prompt()
    for topic in Topic:
        assert topic.value in prompt, f"{topic.value} missing from the prompt"


def test_every_urgency_is_offered_to_the_model() -> None:
    prompt = build_system_prompt()
    for urgency in Urgency:
        assert urgency.value in prompt


def test_the_prompt_states_the_rule_about_numbers() -> None:
    """The rule is enforced in verify.py, not here -- but the model works
    better when it is told, and the test guards against the instruction being
    edited away."""
    prompt = build_system_prompt().lower()
    assert "never calculate" in prompt
    assert "evidence" in prompt


def test_the_prompt_forbids_copying_the_publishers_words() -> None:
    assert "own words" in build_system_prompt().lower()


def test_a_long_article_is_truncated_and_says_so() -> None:
    """A model that is not told its input was cut will summarise as though it
    had the whole piece."""
    prompt = build_user_prompt("Headline", "x" * (MAX_BODY_CHARS * 2), "Business Recorder")
    assert len(prompt) < MAX_BODY_CHARS * 2
    assert "truncated" in prompt


def test_an_article_with_no_body_tells_the_model_not_to_invent_figures() -> None:
    prompt = build_user_prompt("Petrol price raised by Rs2", None, "The News")
    assert "no body text" in prompt
    assert "report no figures" in prompt


def test_the_source_and_date_reach_the_model() -> None:
    prompt = build_user_prompt("Headline", "Body.", "Business Recorder", published="2026-12-05")
    assert "Business Recorder" in prompt
    assert "2026-12-05" in prompt


def test_the_translation_prompt_protects_the_numbers() -> None:
    """An altered figure is worse than no translation, because it looks
    exactly like a real one."""
    assert "number" in TRANSLATION_SYSTEM_PROMPT.lower()
    assert "json" in TRANSLATION_SYSTEM_PROMPT.lower()


def test_the_translation_prompt_carries_the_headline_even_with_no_body() -> None:
    assert "HEADLINE" in build_translation_prompt("کوئی خبر", None)


# -- translation -------------------------------------------------------------

URDU_TITLE = "حکومت کا پیٹرولیم مصنوعات کی نئی قیمتوں کا اعلان"
URDU_BODY = "حکومت نے پیٹرول کی قیمت میں 2 روپے فی لیٹر اضافہ کر دیا ہے۔"


def test_a_good_translation_comes_back_as_english_text() -> None:
    client, _ = make_client(
        [
            _response(
                '{"title": "Government announces new petroleum prices", '
                '"body": "The government has raised petrol by Rs2 per litre."}'
            )
        ]
    )
    result = translate(client, URDU_TITLE, URDU_BODY)

    assert result.ok
    assert result.title == "Government announces new petroleum prices"
    assert "Rs2" in result.body


def test_translation_is_asked_for_at_zero_temperature() -> None:
    """Creativity is actively unwanted here."""
    client, sdk = make_client([_response('{"title": "A headline", "body": null}')])
    translate(client, URDU_TITLE, URDU_BODY)
    assert sdk.completions.calls[0]["temperature"] == 0.0


def test_a_translation_with_no_headline_is_a_failure() -> None:
    """The headline is what a reader sees first and what matching runs
    against, so a translation without one is not usable."""
    client, _ = make_client([_response('{"title": null, "body": "Some English text."}')])
    result = translate(client, URDU_TITLE, URDU_BODY)

    assert not result.ok
    assert "headline" in result.error


def test_a_failed_translation_does_not_raise() -> None:
    client, _ = make_client([_response("I cannot translate this.")])
    result = translate(client, URDU_TITLE, URDU_BODY)

    assert not result.ok
    assert result.title is None


def test_every_translation_leaves_a_row_for_the_reviewer() -> None:
    """The Phase 3 review is reading Urdu beside its English in the admin
    portal, and that is only possible if both were kept."""
    client, _ = make_client(
        [_response('{"title": "New petroleum prices announced", "body": "Petrol up Rs2."}')]
    )
    result = translate(client, URDU_TITLE, URDU_BODY)
    row = result.to_log(
        article_id=11,
        from_language=Language.URDU,
        original_title=URDU_TITLE,
        original_body=URDU_BODY,
    )

    assert row.from_language == Language.URDU
    assert row.to_language == Language.ENGLISH
    assert URDU_TITLE in row.original_snippet
    assert "New petroleum prices announced" in row.translated_snippet
    assert row.latency_ms is not None


def test_a_failed_translation_is_logged_too_with_its_error() -> None:
    client, _ = make_client([_response("not json")])
    result = translate(client, URDU_TITLE, URDU_BODY)
    row = result.to_log(
        article_id=11,
        from_language=Language.URDU,
        original_title=URDU_TITLE,
        original_body=URDU_BODY,
    )

    assert row.status.value == "failed"
    assert row.error

"""Tests for the Groq wrapper, against a fake SDK.

No key and no network. What is being tested is our behaviour when the service
misbehaves -- rate limits, bad JSON, a retired model id -- and the only way to
test that reliably is to make the service misbehave on demand.

The one thing not tested here is whether Groq's API works. That is Groq's job,
and `python -m app.cli test-groq` is how a person checks it.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from groq import APIConnectionError, APIStatusError, RateLimitError

from app.analysis.groq_client import GroqClient, GroqNotConfigured, extract_json
from app.models.enums import LlmPurpose


# -- a fake SDK --------------------------------------------------------------


def _response(content: str, prompt_tokens: int = 100, completion_tokens: int = 50):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=SimpleNamespace(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
        ),
    )


class FakeCompletions:
    """Returns, or raises, whatever the test queued up."""

    def __init__(self, outcomes: list):
        self.outcomes = list(outcomes)
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0) if self.outcomes else self.outcomes
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class FakeSdk:
    def __init__(self, outcomes: list):
        self.completions = FakeCompletions(outcomes)
        self.chat = SimpleNamespace(completions=self.completions)


def make_client(outcomes: list, **kwargs) -> tuple[GroqClient, FakeSdk]:
    client = GroqClient(api_key="test-key-not-real", model="test-model", **kwargs)
    sdk = FakeSdk(outcomes)
    client._client = sdk  # already "connected", so _sdk() returns this
    return client, sdk


def _rate_limit_error(retry_after: str | None = None) -> RateLimitError:
    headers = {"retry-after": retry_after} if retry_after else {}
    response = SimpleNamespace(status_code=429, headers=headers, request=None)
    return RateLimitError("rate limit reached", response=response, body=None)


def _status_error(status: int) -> APIStatusError:
    response = SimpleNamespace(status_code=status, headers={}, request=None)
    error = APIStatusError("bad request", response=response, body=None)
    error.status_code = status
    return error


def _call(client: GroqClient):
    return client.complete("system", "user", LlmPurpose.ANALYSIS)


# -- getting JSON out of a reply ---------------------------------------------


def test_plain_json_is_read() -> None:
    assert extract_json('{"topic": "fuel"}') == {"topic": "fuel"}


def test_json_in_a_markdown_fence_is_read() -> None:
    """Models do this regularly whatever the instructions say, and recovering
    from it costs nothing."""
    assert extract_json('```json\n{"topic": "fuel"}\n```') == {"topic": "fuel"}
    assert extract_json('```\n{"topic": "fuel"}\n```') == {"topic": "fuel"}


def test_json_after_a_sentence_of_commentary_is_read() -> None:
    reply = 'Here is the analysis you asked for:\n{"topic": "fuel", "relevant": true}'
    assert extract_json(reply) == {"topic": "fuel", "relevant": True}


def test_a_reply_with_no_json_gives_nothing() -> None:
    assert extract_json("I'm sorry, I can't help with that.") is None
    assert extract_json("") is None


def test_a_bare_array_is_not_accepted() -> None:
    """The analysis contract is an object. A list is a different answer to a
    different question."""
    assert extract_json('["fuel", "exchange_rate"]') is None


# -- the happy path ----------------------------------------------------------


def test_a_good_call_returns_parsed_data_and_token_counts() -> None:
    client, _ = make_client([_response('{"topic": "fuel"}')])
    result = _call(client)

    assert result.ok
    assert result.data == {"topic": "fuel"}
    assert result.total_tokens == 150
    assert result.retry_count == 0
    assert result.latency_ms is not None
    assert result.error is None


def test_json_mode_is_requested() -> None:
    client, sdk = make_client([_response("{}")])
    _call(client)
    assert sdk.completions.calls[0]["response_format"] == {"type": "json_object"}


def test_a_successful_call_does_not_store_the_raw_reply() -> None:
    """It has already been parsed into columns, and storing it again would be
    a lot of disk for no purpose."""
    client, _ = make_client([_response('{"topic": "fuel"}')])
    row = _call(client).to_log(article_id=7)
    assert row.ok is True
    assert row.raw_response is None
    assert row.article_id == 7


# -- failure -----------------------------------------------------------------


def test_a_rate_limit_is_retried_and_recorded_as_a_rate_limit() -> None:
    """A 429 means slow down, not that something is broken, and the health
    page must not confuse the two."""
    client, sdk = make_client(
        [_rate_limit_error(), _response('{"topic": "fuel"}')],
        max_retries=2,
        min_interval_seconds=0,
    )
    result = _call(client)

    assert result.ok
    assert result.retry_count == 1
    assert len(sdk.completions.calls) == 2


def _daily_limit_error() -> RateLimitError:
    response = SimpleNamespace(status_code=429, headers={}, request=None)
    return RateLimitError(
        "Rate limit reached for model `test-model` in organization `org_x` service tier "
        "`on_demand` on tokens per day (TPD): Limit 100000, Used 99990",
        response=response,
        body=None,
    )


def test_a_day_s_allowance_gone_switches_to_the_fallback_model() -> None:
    """Groq's limits are per model. The analysis pass used to stop for the
    rest of the day at the first per-day 429 with the other model untouched."""
    client, sdk = make_client(
        [_daily_limit_error(), _response('{"topic": "fuel"}')],
        max_retries=1,
        min_interval_seconds=0,
    )
    client.fallback_model = "other-model"
    result = _call(client)

    assert result.ok
    assert result.model == "other-model"
    assert sdk.completions.calls[0]["model"] == "test-model"
    assert sdk.completions.calls[1]["model"] == "other-model"


def test_a_minute_s_limit_waits_rather_than_switching() -> None:
    client, sdk = make_client(
        [_rate_limit_error(), _response('{"topic": "fuel"}')],
        max_retries=1,
        min_interval_seconds=0,
    )
    client.fallback_model = "other-model"
    result = _call(client)

    assert result.ok
    assert result.model == "test-model"
    assert {call["model"] for call in sdk.completions.calls} == {"test-model"}


def test_a_rate_limit_that_never_clears_is_reported_not_raised() -> None:
    client, _ = make_client(
        [_rate_limit_error(), _rate_limit_error()], max_retries=1, min_interval_seconds=0
    )
    result = _call(client)

    assert not result.ok
    assert result.rate_limited
    assert result.http_status == 429
    row = result.to_log()
    assert row.rate_limited is True
    assert row.ok is False


def test_a_retired_model_id_is_not_retried() -> None:
    """A 4xx that is not a 429 is our mistake. Retrying cannot fix a model id
    that no longer exists and only burns quota."""
    client, sdk = make_client([_status_error(404)] * 3, max_retries=2, min_interval_seconds=0)
    result = _call(client)

    assert not result.ok
    assert result.http_status == 404
    assert len(sdk.completions.calls) == 1, "a 404 must not be retried"


def test_a_connection_failure_is_retried() -> None:
    client, sdk = make_client(
        [APIConnectionError(request=None), _response("{}")],
        max_retries=2,
        min_interval_seconds=0,
    )
    assert _call(client).ok
    assert len(sdk.completions.calls) == 2


def test_a_reply_that_is_not_json_is_recorded_as_such_and_kept() -> None:
    """invalid_json is counted separately because a rising rate means the
    prompt needs work, not that Groq is down -- and the raw reply is the only
    way to find out what to change."""
    client, _ = make_client([_response("I cannot analyse this article.")])
    result = _call(client)

    assert not result.ok
    assert result.invalid_json
    row = result.to_log()
    assert row.invalid_json is True
    assert "I cannot analyse this article." in row.raw_response


def test_an_unexpected_exception_does_not_escape() -> None:
    """A call that raises would take down the whole analysis pass. Every
    outcome has to be a result that can be written to the log."""
    client, _ = make_client([ValueError("something nobody predicted")], min_interval_seconds=0)
    result = _call(client)

    assert not result.ok
    assert "ValueError" in result.error


# -- configuration -----------------------------------------------------------


def test_a_missing_key_raises_rather_than_logging_a_failed_call() -> None:
    """A missing key is a deployment that was not finished, not a call that
    failed, and recording it as one would corrupt the failure rate."""
    client = GroqClient(api_key="", model="test-model")
    assert not client.configured
    with pytest.raises(GroqNotConfigured):
        client.complete("system", "user", LlmPurpose.ANALYSIS)


def test_the_api_key_never_reaches_an_error_message() -> None:
    secret = "gsk_pretend_this_is_a_real_key_0123456789"
    client, _ = make_client([_status_error(401)], min_interval_seconds=0)
    client._api_key = secret
    result = _call(client)

    assert not result.ok
    for field in (result.error, result.raw_response, str(result.to_log().error)):
        assert secret not in (field or "")


def test_the_log_row_carries_everything_the_admin_page_needs() -> None:
    client, _ = make_client([_response('{"ok": true}')])
    row = _call(client).to_log(article_id=3)

    assert row.purpose == LlmPurpose.ANALYSIS
    assert row.model == "test-model"
    assert row.started_at is not None
    assert row.latency_ms is not None
    assert row.prompt_tokens == 100
    assert row.completion_tokens == 50
    assert row.total_tokens == 150

"""Tests for email delivery and the signed links inside a message.

No network and no database. What is tested is the shape of what each provider
sends, the rules about what we refuse to send at all, and the tokens that have
to keep working in an inbox for years.
"""

from __future__ import annotations

import datetime as dt

import httpx
import pytest

from app.alerts.tokens import (
    PREFERENCES_MAX_AGE_SECONDS,
    PURPOSE_PREFERENCES,
    PURPOSE_UNSUBSCRIBE,
    make_token,
    read_token,
    unsubscribe_url,
)
from app.email import EmailError, EmailMessage, SendResult, get_provider
from app.email.providers import BrevoProvider, ConsoleProvider, ResendProvider

KEY = "test-key-not-a-real-one"


def message(**overrides) -> EmailMessage:
    base = {
        "to": "owner@hussaintraders.pk",
        "to_name": "Imran Hussain",
        "subject": "Petrol up Rs2 per litre",
        "html": "<p>The government raised petrol by Rs2.</p>",
        "text": "The government raised petrol by Rs2.",
    }
    base.update(overrides)
    return EmailMessage(**base)


# -- what we refuse to send --------------------------------------------------


def test_a_good_message_passes_validation() -> None:
    assert message().validate() is None


@pytest.mark.parametrize(
    "address",
    ["someone@example.com", "test@example.org", "x@demo.marketgrind.invalid", "a@my.test"],
)
def test_reserved_domains_are_refused(address: str) -> None:
    """A test fixture that leaks into production must not become an email to
    a stranger. These domains are reserved and can never belong to anyone."""
    assert "refusing to send" in (message(to=address).validate() or "")


@pytest.mark.parametrize(
    "address",
    ["", "not-an-address", "a@b", "two@@at.pk", "spaces in@x.pk", "a@localhost"],
)
def test_malformed_addresses_are_refused(address: str) -> None:
    assert message(to=address).validate() is not None


def test_a_message_needs_both_bodies() -> None:
    """A plain-text alternative is not politeness: it is what a text-only
    client shows and a large part of what keeps us out of the spam folder."""
    assert "plain-text" in (message(text="").validate() or "")
    assert "plain-text" in (message(html="").validate() or "")


def test_a_message_needs_a_subject() -> None:
    assert message(subject="   ").validate() == "no subject"


# -- headers -----------------------------------------------------------------


def test_an_unsubscribe_url_becomes_one_click_headers() -> None:
    """Mail providers increasingly require these for bulk mail, and a reader
    who cannot find the unsubscribe link reports spam instead."""
    headers = message(unsubscribe_url="https://app.marketgrind.pk/unsubscribe?t=x").all_headers()
    assert headers["List-Unsubscribe"] == "<https://app.marketgrind.pk/unsubscribe?t=x>"
    assert headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"


def test_no_unsubscribe_url_means_no_headers() -> None:
    assert message().all_headers() == {}


# -- the console provider ----------------------------------------------------


def test_the_console_provider_reports_success_without_sending(capsys) -> None:
    result = ConsoleProvider().send(message())
    assert result.ok
    assert result.provider == "console"
    assert "The government raised petrol" in capsys.readouterr().out


def test_the_console_provider_still_validates() -> None:
    """It is a real implementation, not a stub, so a bad message shows up
    locally rather than in production."""
    result = ConsoleProvider().send(message(to="x@example.com"))
    assert not result.ok
    # A refusal is a decision, not a delivery that might work next time.
    # Reported as a plain failure, the sender handed the articles back and
    # tried the same reserved address again every pass, writing a fresh
    # "failed" row on the reader's alerts page each time.
    assert result.suppressed


def test_the_console_provider_survives_a_character_the_console_cannot_encode(
    monkeypatch,
) -> None:
    """A worker whose output is redirected to a file on Windows writes in
    the system code page. A non-breaking hyphen in an article summary raised
    out of `print`, after the articles had been claimed as sent."""
    import io
    import sys

    stream = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict")
    monkeypatch.setattr(sys, "stdout", stream)

    result = ConsoleProvider().send(message(text="December‑February bills"))

    assert result.ok
    stream.flush()
    written = stream.buffer.getvalue().decode("cp1252")
    assert "December?February" in written


def test_console_is_the_default_so_development_cannot_email_a_stranger() -> None:
    assert get_provider().name == "console"


def test_an_unknown_provider_name_is_refused_with_the_valid_ones() -> None:
    with pytest.raises(EmailError, match="brevo"):
        get_provider("sendgrid")


# -- the HTTP providers ------------------------------------------------------


class FakePost:
    """Stands in for httpx.post and records what it was given."""

    def __init__(self, status_code: int = 200, body: dict | None = None,
                 raises: Exception | None = None) -> None:
        self.status_code = status_code
        self.body = body if body is not None else {"id": "msg_123", "messageId": "<abc@brevo>"}
        self.raises = raises
        self.calls: list[dict] = []

    def __call__(self, url, **kwargs):
        self.calls.append({"url": url, **kwargs})
        if self.raises:
            raise self.raises
        return httpx.Response(
            self.status_code, json=self.body, request=httpx.Request("POST", url)
        )


@pytest.fixture
def fake_post(monkeypatch):
    post = FakePost()
    monkeypatch.setattr(httpx, "post", post)
    return post


def test_resend_sends_the_shape_resend_expects(fake_post) -> None:
    result = ResendProvider(api_key=KEY, sender="alerts@marketgrind.pk", sender_name="MarketGrind").send(
        message(unsubscribe_url="https://app.marketgrind.pk/unsubscribe?t=x")
    )

    assert result.ok
    assert result.message_id == "msg_123"

    call = fake_post.calls[0]
    assert call["url"] == "https://api.resend.com/emails"
    assert call["headers"]["Authorization"] == f"Bearer {KEY}"

    payload = call["json"]
    assert payload["from"] == "MarketGrind <alerts@marketgrind.pk>"
    assert payload["to"] == ["owner@hussaintraders.pk"]
    assert payload["html"] and payload["text"]
    assert payload["headers"]["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"


def test_brevo_sends_the_shape_brevo_expects(fake_post) -> None:
    result = BrevoProvider(api_key=KEY, sender="alerts@marketgrind.pk", sender_name="MarketGrind").send(
        message()
    )

    assert result.ok
    assert result.message_id == "<abc@brevo>"

    call = fake_post.calls[0]
    assert call["url"] == "https://api.brevo.com/v3/smtp/email"
    assert call["headers"]["api-key"] == KEY
    assert "Authorization" not in call["headers"]

    payload = call["json"]
    assert payload["sender"] == {"email": "alerts@marketgrind.pk", "name": "MarketGrind"}
    assert payload["to"] == [{"email": "owner@hussaintraders.pk", "name": "Imran Hussain"}]
    assert payload["htmlContent"] and payload["textContent"]


def test_both_providers_are_reachable_through_the_same_interface(fake_post) -> None:
    """The whole point of the interface: switching provider is a line in .env,
    not a rewrite."""
    for provider in (
        ResendProvider(api_key=KEY, sender="a@marketgrind.pk"),
        BrevoProvider(api_key=KEY, sender="a@marketgrind.pk"),
    ):
        assert provider.send(message()).ok


def test_a_provider_error_is_returned_not_raised(fake_post, monkeypatch) -> None:
    """An exception escaping here would stop a digest run partway through and
    leave some users emailed and others not, with no record of which."""
    monkeypatch.setattr(httpx, "post", FakePost(status_code=422, body={"message": "bad sender"}))
    result = ResendProvider(api_key=KEY, sender="a@marketgrind.pk").send(message())

    assert not result.ok
    assert result.status_code == 422
    assert "bad sender" in result.error


def test_a_timeout_is_reported_not_raised(monkeypatch) -> None:
    monkeypatch.setattr(httpx, "post", FakePost(raises=httpx.TimeoutException("too slow")))
    result = ResendProvider(api_key=KEY, sender="a@marketgrind.pk").send(message())
    assert not result.ok
    assert "timed out" in result.error


def test_the_api_key_never_reaches_an_error_message(monkeypatch) -> None:
    secret = "re_this_is_a_real_looking_key_0123456789"
    monkeypatch.setattr(httpx, "post", FakePost(status_code=401, body={"message": "unauthorised"}))
    result = ResendProvider(api_key=secret, sender="a@marketgrind.pk").send(message())

    assert not result.ok
    assert secret not in (result.error or "")


def test_a_missing_key_raises_rather_than_recording_a_delivery_failure() -> None:
    """A missing key is a deployment that was not finished, not a bounce.
    Recording it as one would corrupt the delivery statistics."""
    with pytest.raises(EmailError, match="EMAIL_API_KEY"):
        ResendProvider(api_key="", sender="a@marketgrind.pk").send(message())


def test_verify_reports_configuration_without_sending(fake_post) -> None:
    assert ResendProvider(api_key=KEY, sender="a@marketgrind.pk").verify().ok
    assert not ResendProvider(api_key="", sender="a@marketgrind.pk").verify().ok
    assert fake_post.calls == [], "verify must not send anything"


def test_a_refused_message_is_suppressed_rather_than_failed(fake_post) -> None:
    """A suppression is correct behaviour; a failure is not. Counting them
    together would make the bounce rate meaningless."""
    result = ResendProvider(api_key=KEY, sender="a@marketgrind.pk").send(
        message(to="x@example.com")
    )
    assert result.suppressed
    assert result.status_word == "suppressed"
    assert fake_post.calls == []


def test_many_messages_are_sent_one_at_a_time(fake_post) -> None:
    """Deliberately not a batch call: a batch fails as a unit, and losing
    forty messages because one address was malformed is the worse outcome."""
    results = ResendProvider(api_key=KEY, sender="a@marketgrind.pk").send_many(
        [message(), message(to="other@company.pk")]
    )
    assert len(results) == 2
    assert len(fake_post.calls) == 2


# -- signed links ------------------------------------------------------------


def test_an_unsubscribe_token_round_trips() -> None:
    token = make_token(7, PURPOSE_UNSUBSCRIBE)
    assert read_token(token, PURPOSE_UNSUBSCRIBE) == 7


def test_an_unsubscribe_token_never_expires() -> None:
    """Deliberate. A dead unsubscribe link in a two-year-old email is how a
    sender gets reported as spam instead."""
    ancient = dt.datetime.now(dt.UTC) - dt.timedelta(days=900)
    assert read_token(make_token(7, PURPOSE_UNSUBSCRIBE, now=ancient), PURPOSE_UNSUBSCRIBE) == 7


def test_a_preferences_token_does_expire() -> None:
    """It shows settings rather than performing one safe action, so a working
    key to an account should not sit in an inbox indefinitely."""
    old = dt.datetime.now(dt.UTC) - dt.timedelta(seconds=PREFERENCES_MAX_AGE_SECONDS + 60)
    assert (
        read_token(
            make_token(7, PURPOSE_PREFERENCES, now=old),
            PURPOSE_PREFERENCES,
            max_age=PREFERENCES_MAX_AGE_SECONDS,
        )
        is None
    )


def test_a_token_cannot_be_used_for_a_different_purpose() -> None:
    """An unsubscribe link must not be a way into somebody's settings."""
    token = make_token(7, PURPOSE_UNSUBSCRIBE)
    assert read_token(token, PURPOSE_PREFERENCES) is None


def test_changing_the_user_id_invalidates_the_token() -> None:
    import base64
    import json

    token = make_token(7, PURPOSE_UNSUBSCRIBE)
    body, _, tag = token.rpartition(".")
    payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    payload["uid"] = 1
    forged = (
        base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
        .decode()
        .rstrip("=")
    )
    assert read_token(f"{forged}.{tag}", PURPOSE_UNSUBSCRIBE) is None


@pytest.mark.parametrize("token", [None, "", "rubbish", "a.b", "...", "x" * 400])
def test_rubbish_tokens_are_refused_rather_than_raising(token) -> None:
    assert read_token(token, PURPOSE_UNSUBSCRIBE) is None


def test_the_unsubscribe_url_is_built_against_the_configured_host() -> None:
    url = unsubscribe_url(7, "https://app.marketgrind.pk/")
    assert url.startswith("https://app.marketgrind.pk/unsubscribe?t=")
    assert "//unsubscribe" not in url, "a trailing slash must not double up"


def test_a_send_result_names_its_own_outcome() -> None:
    assert SendResult(ok=True, provider="resend").status_word == "sent"
    assert SendResult(ok=False, provider="resend").status_word == "failed"
    assert SendResult(ok=False, provider="resend", suppressed=True).status_word == "suppressed"

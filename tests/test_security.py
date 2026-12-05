"""Tests for passwords, sessions and CSRF.

Writing authentication rather than installing it means the tests have to earn
that choice. These cover the properties that actually matter: a stolen hash
does not reveal the password, a tampered cookie is refused, and an expired one
stops working.
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.web.security import (
    SESSION_MAX_AGE_SECONDS,
    csrf_ok,
    hash_password,
    needs_rehash,
    new_csrf_token,
    read_session,
    sign_session,
    verify_password,
)

PASSWORD = "correct horse battery staple"


# -- passwords ---------------------------------------------------------------


def test_a_password_verifies_against_its_own_hash() -> None:
    assert verify_password(PASSWORD, hash_password(PASSWORD))


def test_the_wrong_password_does_not() -> None:
    stored = hash_password(PASSWORD)
    assert not verify_password("correct horse battery stapl", stored)
    assert not verify_password(PASSWORD.upper(), stored)
    assert not verify_password("", stored)


def test_the_same_password_hashes_differently_every_time() -> None:
    """Each hash carries its own random salt. Without that, two users with the
    same password would be visibly identical in the database."""
    first, second = hash_password(PASSWORD), hash_password(PASSWORD)
    assert first != second
    assert verify_password(PASSWORD, first)
    assert verify_password(PASSWORD, second)


def test_the_password_is_not_recoverable_from_the_hash() -> None:
    stored = hash_password(PASSWORD)
    assert PASSWORD not in stored
    for word in PASSWORD.split():
        assert word not in stored


def test_the_hash_records_the_settings_it_was_made_with() -> None:
    """So that raising the cost later does not invalidate existing hashes --
    each one is verified with the parameters it was created under."""
    stored = hash_password(PASSWORD)
    assert stored.startswith("scrypt$")
    assert len(stored.split("$")) == 6
    assert not needs_rehash(stored)


def test_a_hash_from_weaker_settings_is_flagged() -> None:
    assert needs_rehash("scrypt$1024$8$1$c2FsdA$aGFzaA")
    assert needs_rehash("bcrypt$whatever")
    assert needs_rehash("")


def test_rubbish_in_the_hash_column_is_refused_not_raised() -> None:
    """A corrupt row must fail the login, not take the page down."""
    for stored in ("", "not-a-hash", "scrypt$a$b$c$d$e", "scrypt$16384$8$1$!!!$!!!"):
        assert verify_password(PASSWORD, stored) is False


def test_an_empty_password_is_refused_at_hashing_time() -> None:
    with pytest.raises(ValueError):
        hash_password("")


# -- sessions ----------------------------------------------------------------


def test_a_session_round_trips() -> None:
    cookie = sign_session({"uid": 7, "csrf": "abc"})
    session = read_session(cookie)
    assert session is not None
    assert session["uid"] == 7
    assert session["csrf"] == "abc"


def test_a_tampered_payload_is_refused() -> None:
    """The whole point of signing. Changing uid from 7 to 1 must not work."""
    cookie = sign_session({"uid": 7})
    body, _, tag = cookie.rpartition(".")

    import base64
    import json

    payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    payload["uid"] = 1
    forged = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    ).decode().rstrip("=")

    assert read_session(f"{forged}.{tag}") is None


def test_a_bad_signature_is_refused() -> None:
    body, _, _ = sign_session({"uid": 7}).rpartition(".")
    assert read_session(f"{body}.notthetag") is None


def test_rubbish_is_refused_rather_than_raising() -> None:
    for cookie in (None, "", "no-dot", "...", "a.b", "!!!.???"):
        assert read_session(cookie) is None


def test_an_expired_session_is_refused() -> None:
    issued = dt.datetime.now(dt.UTC) - dt.timedelta(seconds=SESSION_MAX_AGE_SECONDS + 60)
    cookie = sign_session({"uid": 7}, now=issued)
    assert read_session(cookie) is None


def test_a_session_inside_its_lifetime_is_accepted() -> None:
    issued = dt.datetime.now(dt.UTC) - dt.timedelta(seconds=SESSION_MAX_AGE_SECONDS - 60)
    assert read_session(sign_session({"uid": 7}, now=issued)) is not None


def test_a_session_issued_in_the_future_is_refused() -> None:
    """A clock problem or a forgery; either way not something to accept."""
    issued = dt.datetime.now(dt.UTC) + dt.timedelta(hours=2)
    assert read_session(sign_session({"uid": 7}, now=issued)) is None


def test_a_session_with_no_issue_time_is_refused() -> None:
    """Without `iat` the cookie would never expire, which is the one thing a
    signed cookie must not be allowed to do."""
    import base64
    import hashlib
    import hmac
    import json

    from app.config import get_settings

    body = base64.urlsafe_b64encode(json.dumps({"uid": 7}).encode()).decode().rstrip("=")
    key = get_settings().secret_key.get_secret_value().encode()
    tag = base64.urlsafe_b64encode(
        hmac.new(key, body.encode(), hashlib.sha256).digest()
    ).decode().rstrip("=")

    assert read_session(f"{body}.{tag}") is None


# -- CSRF --------------------------------------------------------------------


def test_the_matching_token_passes() -> None:
    token = new_csrf_token()
    assert csrf_ok({"csrf": token}, token)


def test_a_different_token_fails() -> None:
    assert not csrf_ok({"csrf": new_csrf_token()}, new_csrf_token())


def test_a_missing_token_fails() -> None:
    token = new_csrf_token()
    assert not csrf_ok({"csrf": token}, "")
    assert not csrf_ok({"csrf": token}, None)
    assert not csrf_ok({}, token)
    assert not csrf_ok(None, token)


def test_tokens_are_not_predictable() -> None:
    assert len({new_csrf_token() for _ in range(50)}) == 50

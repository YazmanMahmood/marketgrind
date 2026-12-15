"""Passwords, sessions and CSRF, out of the standard library.

Adding nothing new for this was a deliberate choice, and worth explaining
because "wrote my own auth" is normally a warning sign.

**Passwords** use `hashlib.scrypt`, which is in the standard library and is a
real password-hashing function -- memory-hard, salted, with tunable cost. It
is not a hand-rolled scheme; it is RFC 7914, and Python ships it. bcrypt or
argon2 would be equally good and would each add a dependency the brief asks
me to check before taking.

**Sessions** are a signed cookie: a small JSON payload with an HMAC-SHA256
tag over it, keyed on SECRET_KEY. The server stores nothing, the client
cannot alter the payload without invalidating the tag, and `hmac.compare_digest`
keeps the comparison constant-time. There is no session store to keep in sync
and nothing extra to run.

The one thing a signed cookie cannot do is be revoked before it expires. For
an admin portal with a handful of accounts and a short lifetime that is an
acceptable trade; `SESSION_MAX_AGE_SECONDS` is what bounds it. If this ever
needs real revocation, the fix is a server-side session table, not a bigger
cookie.
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import json
import secrets
from typing import Any

from app.config import get_settings

#: Short enough that nobody gives up, long enough to be worth having. NIST
#: stopped recommending character-class rules years ago -- length is what
#: matters, and a rule demanding a symbol just produces "Password1!".
#:
#: Here rather than beside the form that first enforced it, because the JSON
#: API now registers accounts too and two modules disagreeing about how long
#: a password must be is a difference nobody would notice until it mattered.
MIN_PASSWORD_LENGTH = 12

#: scrypt cost parameters. n=2**14 with r=8, p=1 is the widely used
#: interactive-login setting: about 16 MB of memory and a few tens of
#: milliseconds per hash. Slow enough to make a stolen database expensive to
#: attack, fast enough that nobody notices logging in.
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
SALT_BYTES = 16

#: How long the signed cookie is honoured. The same fortnight as the session
#: row's sliding lifetime in `app/web/sessions.py`, which is what actually
#: bounds a login: the row is deleted on sign-out and on a password change,
#: so the cookie outliving it costs nothing. It used to be twelve hours
#: while the row promised fourteen days, and every reader was signed out
#: at lunchtime on the second day with the page still saying they were in.
SESSION_MAX_AGE_SECONDS = 14 * 24 * 60 * 60

SESSION_COOKIE = "mg_session"
CSRF_FIELD = "csrf_token"

_PREFIX = "scrypt"


# -- passwords ---------------------------------------------------------------


def hash_password(password: str) -> str:
    """Hash a password for storage.

    The returned string carries its own parameters, so raising the cost later
    does not invalidate existing hashes -- each one is verified with the
    settings it was created under.
    """
    if not password:
        raise ValueError("refusing to hash an empty password")

    salt = secrets.token_bytes(SALT_BYTES)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
        maxmem=SCRYPT_N * SCRYPT_R * 256,
    )
    return "$".join(
        [
            _PREFIX,
            str(SCRYPT_N),
            str(SCRYPT_R),
            str(SCRYPT_P),
            _b64(salt),
            _b64(derived),
        ]
    )


def verify_password(password: str, stored: str) -> bool:
    """Check a password against a stored hash. Never raises."""
    if not password or not stored:
        return False
    try:
        prefix, n, r, p, salt_b64, expected_b64 = stored.split("$")
        if prefix != _PREFIX:
            return False
        n, r, p = int(n), int(r), int(p)
        salt = _unb64(salt_b64)
        expected = _unb64(expected_b64)
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=len(expected),
            maxmem=n * r * 256,
        )
    except (ValueError, TypeError, MemoryError):
        return False
    return hmac.compare_digest(derived, expected)


def needs_rehash(stored: str) -> bool:
    """Whether a stored hash was made with weaker settings than we now use."""
    try:
        prefix, n, r, p, _, _ = stored.split("$")
    except ValueError:
        return True
    return prefix != _PREFIX or (int(n), int(r), int(p)) != (SCRYPT_N, SCRYPT_R, SCRYPT_P)


# -- sessions ----------------------------------------------------------------


def _key() -> bytes:
    secret = get_settings().secret_key.get_secret_value()
    if not secret:
        # Only reachable in development, where get_settings() generates a
        # throwaway key; production validation refuses to start without one.
        raise RuntimeError("SECRET_KEY is not set, so sessions cannot be signed")
    return secret.encode("utf-8")


def sign_session(data: dict[str, Any], now: dt.datetime | None = None) -> str:
    """Make a signed cookie value carrying `data`."""
    now = now or dt.datetime.now(dt.UTC)
    payload = {**data, "iat": int(now.timestamp())}
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    body = _b64(raw)
    tag = _b64(hmac.new(_key(), body.encode("ascii"), hashlib.sha256).digest())
    return f"{body}.{tag}"


def read_session(
    cookie: str | None,
    max_age: int = SESSION_MAX_AGE_SECONDS,
    now: dt.datetime | None = None,
) -> dict[str, Any] | None:
    """Verify and decode a session cookie. Returns None for anything wrong.

    "Anything wrong" covers a tampered payload, a bad signature, an expired
    cookie and plain rubbish, and they are deliberately not distinguished --
    the caller's response to all four is identical, and telling a client which
    one it was gives away more than it helps.
    """
    if not cookie or "." not in cookie:
        return None

    body, _, tag = cookie.rpartition(".")
    try:
        expected = hmac.new(_key(), body.encode("ascii"), hashlib.sha256).digest()
        if not hmac.compare_digest(_unb64(tag), expected):
            return None
        payload = json.loads(_unb64(body))
    except Exception:
        return None

    if not isinstance(payload, dict):
        return None

    issued = payload.get("iat")
    if not isinstance(issued, int):
        return None
    now = now or dt.datetime.now(dt.UTC)
    age = now.timestamp() - issued
    # A cookie issued in the future means a clock problem or a forgery
    # attempt; either way it is not something to accept.
    if age < -60 or age > max_age:
        return None

    return payload


def session_cookie_kwargs(secure: bool) -> dict[str, Any]:
    """The flags every session cookie is set with.

    `secure` is off in development because there is no HTTPS on localhost and
    a Secure cookie would simply never be stored, making login appear broken.
    """
    return {
        "httponly": True,
        "samesite": "lax",
        "secure": secure,
        "max_age": SESSION_MAX_AGE_SECONDS,
        "path": "/",
    }


# -- CSRF --------------------------------------------------------------------


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def csrf_ok(session: dict[str, Any] | None, submitted: str | None) -> bool:
    """Compare the token in the form against the one in the session."""
    if not session or not submitted:
        return False
    expected = session.get("csrf")
    if not isinstance(expected, str) or not expected:
        return False
    return hmac.compare_digest(expected, submitted)


# -- helpers -----------------------------------------------------------------


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)

"""Signed links for emails.

An unsubscribe link has to work for somebody who is not signed in, on a device
they have never used, possibly years later. So it carries who it is for and
what it does, signed, rather than pointing at a row in a table of one-time
codes that has to be kept forever.

Three properties matter:

- **It cannot be guessed.** Changing the user id invalidates the signature.
- **It does only one thing.** An unsubscribe token cannot be used to sign in;
  the purpose is inside the signed payload, and a mismatch is refused.
- **It does not expire.** Deliberately. An unsubscribe link in a two-year-old
  email must still work -- a dead unsubscribe link is how a sender ends up
  reported as spam instead.

The preferences link is the same mechanism with a different purpose, and it
*does* expire, because it shows settings rather than performing one safe,
irreversible action.
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import json
from typing import Any

from app.config import get_settings

#: How long a settings link stays usable. A fortnight covers somebody who
#: reads an email a week late, without leaving a working key to an account's
#: preferences in an inbox indefinitely.
PREFERENCES_MAX_AGE_SECONDS = 14 * 24 * 60 * 60

PURPOSE_UNSUBSCRIBE = "unsubscribe"
PURPOSE_PREFERENCES = "preferences"


def _key() -> bytes:
    secret = get_settings().secret_key.get_secret_value()
    if not secret:
        raise RuntimeError("SECRET_KEY is not set, so email links cannot be signed")
    # A separate key from the session cookie's, derived from the same secret.
    # A token signed for one purpose is then not even the right shape for the
    # other, which is one more thing that has to go wrong before it matters.
    return hashlib.sha256(b"marketgrind.email." + secret.encode()).digest()


def make_token(user_id: int, purpose: str, now: dt.datetime | None = None) -> str:
    payload = {
        "uid": int(user_id),
        "p": purpose,
        "iat": int((now or dt.datetime.now(dt.UTC)).timestamp()),
    }
    body = _b64(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
    tag = _b64(hmac.new(_key(), body.encode("ascii"), hashlib.sha256).digest())
    return f"{body}.{tag}"


def read_unverified_payload(token: str | None) -> dict | None:
    """The token's claims without checking the signature. Only for choosing
    what to verify against; nothing in it is trusted until `read_token` has
    accepted the same token."""
    if not token or "." not in token:
        return None
    body = token.rpartition(".")[0]
    try:
        data = json.loads(_unb64(body))
    except Exception:  # noqa: BLE001 -- rubbish in, None out
        return None
    return data if isinstance(data, dict) else None


def read_token(
    token: str | None,
    purpose: str,
    max_age: int | None = None,
    now: dt.datetime | None = None,
) -> int | None:
    """The user id in this token, or None if it is not usable.

    Everything wrong gives the same answer -- a bad signature, the wrong
    purpose, an expired token, rubbish -- because the caller's response to all
    of them is the same page, and distinguishing them tells an attacker which
    part they got right.
    """
    if not token or "." not in token:
        return None

    body, _, tag = token.rpartition(".")
    try:
        expected = hmac.new(_key(), body.encode("ascii"), hashlib.sha256).digest()
        if not hmac.compare_digest(_unb64(tag), expected):
            return None
        payload: Any = json.loads(_unb64(body))
    except Exception:
        return None

    if not isinstance(payload, dict) or payload.get("p") != purpose:
        return None

    user_id = payload.get("uid")
    if not isinstance(user_id, int):
        return None

    if max_age is not None:
        issued = payload.get("iat")
        if not isinstance(issued, int):
            return None
        age = (now or dt.datetime.now(dt.UTC)).timestamp() - issued
        if age < -60 or age > max_age:
            return None

    return user_id


def unsubscribe_url(user_id: int, base_url: str) -> str:
    return f"{base_url.rstrip('/')}/unsubscribe?t={make_token(user_id, PURPOSE_UNSUBSCRIBE)}"


def preferences_url(user_id: int, base_url: str) -> str:
    return f"{base_url.rstrip('/')}/settings/email?t={make_token(user_id, PURPOSE_PREFERENCES)}"


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))

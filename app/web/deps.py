"""Request dependencies: who is asking, and may they.

Kept apart from the routes so that the admin portal and the user pages share
one definition of "signed in" rather than growing two.

The cookie carries a session id and a CSRF token, signed. The signature means
a forged id never reaches a database lookup; the `sessions` row means a stolen
cookie stops working the moment the session is deleted. See `sessions.py` for
why it is arranged that way.
"""

from __future__ import annotations

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.logging import get_logger
from app.models.user import User
from app.web import sessions
from app.web.security import (
    SESSION_COOKIE,
    new_csrf_token,
    read_session,
    session_cookie_kwargs,
    sign_session,
)

log = get_logger("web")


class NotLoggedIn(Exception):
    """Raised by `require_admin`, turned into a redirect by the handler in
    app/main.py. An exception rather than a returned response, so a route body
    cannot carry on with `user = None` by accident.

    Only the admin portal raises it now. The customer pages that used to are
    served by Next, and the JSON they call answers 401 so that `fetch` can
    tell a signed-out user from data -- see app/api/v1/deps.py.
    """

    def __init__(self, next_url: str = "/", admin: bool = False) -> None:
        self.next_url = next_url
        self.admin = admin
        super().__init__("not logged in")


def _cookie_payload(request: Request) -> dict | None:
    return read_session(request.cookies.get(SESSION_COOKIE))


def current_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    """The signed-in user, or None. Never raises."""
    payload = _cookie_payload(request)
    if not payload:
        return None

    session_id = payload.get("sid")
    if not isinstance(session_id, str):
        return None

    return sessions.resolve(db, session_id)


def require_admin(
    request: Request,
    user: User | None = Depends(current_user),
) -> User:
    """Admin pages.

    A signed-in non-admin is treated exactly like a stranger, so the portal's
    existence is not confirmed to an ordinary user who guesses the URL.
    """
    if user is None or not user.is_admin:
        raise NotLoggedIn(next_url=str(request.url.path), admin=True)
    return user


def start_session(request: Request, response, db: Session, user: User) -> str:
    """Sign a user in: create the row, set the cookie, return the CSRF token."""
    settings = get_settings()
    record = sessions.create(
        db,
        user,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    csrf = new_csrf_token()
    # Secure whenever the request itself came over https, not only when the
    # deployment remembered to say it is production: a cookie sent in clear
    # once is a session somebody else can hold. `request.url.scheme` is
    # what uvicorn derives from X-Forwarded-Proto behind a trusted proxy.
    over_https = request.url.scheme == "https" or (
        request.headers.get("x-forwarded-proto", "").split(",")[0].strip() == "https"
    )
    response.set_cookie(
        SESSION_COOKIE,
        sign_session({"sid": record.id, "csrf": csrf}),
        **session_cookie_kwargs(secure=settings.environment == "production" or over_https),
    )
    return csrf


def end_session(request: Request, response, db: Session) -> None:
    payload = _cookie_payload(request)
    if payload and isinstance(payload.get("sid"), str):
        sessions.destroy(db, payload["sid"])
    response.delete_cookie(SESSION_COOKIE, path="/")


def session_id_of(request: Request) -> str | None:
    payload = _cookie_payload(request)
    value = (payload or {}).get("sid")
    return value if isinstance(value, str) else None


def csrf_token_for(request: Request) -> str:
    """The CSRF token in the current session, for putting in a form."""
    token = (_cookie_payload(request) or {}).get("csrf")
    return token if isinstance(token, str) else ""


def safe_next(url: str | None, fallback: str = "/overview") -> str:
    """Where it is safe to send somebody after they sign in.

    Only a path inside this application. An open redirect on a login page is
    a phishing tool: the link looks like ours, the login is ours, and the
    victim lands somewhere else entirely with their guard down.

    `//evil.example` is the case worth naming -- a browser reads it as a
    protocol-relative URL and leaves the site, even though it starts with a
    slash. A backslash is rejected for the same reason: some browsers
    normalise it to a forward slash.
    """
    if not url or not url.startswith("/"):
        return fallback
    if url.startswith("//") or url.startswith("/\\") or "\\" in url[:3]:
        return fallback
    return url

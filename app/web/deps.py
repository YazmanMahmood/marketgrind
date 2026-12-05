"""Request dependencies: who is asking, and may they.

Kept apart from the routes so that the admin portal and the Phase 7 user
pages share one definition of "logged in" rather than growing two.
"""

from __future__ import annotations

import datetime as dt

from fastapi import Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.logging import get_logger
from app.models.user import User
from app.web.security import (
    SESSION_COOKIE,
    new_csrf_token,
    read_session,
    session_cookie_kwargs,
    sign_session,
)

log = get_logger("web")


class NotLoggedIn(Exception):
    """Raised by require_admin, turned into a redirect by the handler in
    app/main.py. An exception rather than a returned response so that a route
    body cannot carry on with `user = None` by accident."""

    def __init__(self, next_url: str = "/admin") -> None:
        self.next_url = next_url
        super().__init__("not logged in")


def current_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    """The logged-in user, or None. Never raises."""
    session = read_session(request.cookies.get(SESSION_COOKIE))
    if not session:
        return None

    user_id = session.get("uid")
    if not isinstance(user_id, int):
        return None

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        return None
    return user


def require_admin(
    request: Request,
    user: User | None = Depends(current_user),
) -> User:
    """Admin pages. Anyone else is sent to the login page.

    A logged-in non-admin is treated exactly like a logged-out visitor, so
    that the portal's existence is not confirmed to an ordinary user who
    guesses the URL.
    """
    if user is None or not user.is_admin:
        raise NotLoggedIn(next_url=str(request.url.path))
    return user


def start_session(response, user: User) -> str:
    """Log a user in: set the cookie, and return the CSRF token for the page."""
    settings = get_settings()
    csrf = new_csrf_token()
    response.set_cookie(
        SESSION_COOKIE,
        sign_session({"uid": user.id, "csrf": csrf}),
        **session_cookie_kwargs(secure=settings.environment == "production"),
    )
    return csrf


def end_session(response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")


def csrf_token_for(request: Request) -> str:
    """The CSRF token in the current session, for putting in a form."""
    session = read_session(request.cookies.get(SESSION_COOKIE)) or {}
    token = session.get("csrf")
    return token if isinstance(token, str) else ""


def login_redirect(next_url: str = "/admin") -> RedirectResponse:
    target = "/admin/login"
    if next_url and next_url != "/admin":
        target = f"/admin/login?next={next_url}"
    return RedirectResponse(target, status_code=303)


def record_login(db: Session, user: User) -> None:
    user.last_login_at = dt.datetime.now(dt.UTC)
    db.commit()

"""Who may call a JSON route, and with what.

Two dependencies, kept apart from the routes themselves so that a second
module of routes can use them without importing the first. `router.py` grew
to the point where the settings forms wanted a file of their own, and that
file needs these — a direct import would have been circular.

Both are deliberately expressed as dependencies rather than checks inside
each handler. A check inside a handler is one somebody eventually forgets to
write, and the thing they forget is an authorisation check.
"""

from __future__ import annotations

from fastapi import Depends, HTTPException, Request

from app.models.user import User
from app.web.deps import current_user
from app.web.security import SESSION_COOKIE, csrf_ok, read_session


def require_api_user(user: User | None = Depends(current_user)) -> User:
    """The signed-in user, or 401.

    A JSON 401 rather than the 303 the HTML pages use. `fetch` follows
    redirects, so a redirect here would hand the client a login page with a
    200 and no way to tell it apart from data.
    """
    if user is None:
        raise HTTPException(status_code=401, detail="Not signed in.")
    return user


def require_csrf(request: Request) -> None:
    """Every mutating route depends on this.

    The token comes from `GET /api/v1/me` -- or from the sign-in response
    that started the session -- and goes back in a header. A custom header is
    unforgeable cross-origin, which `SameSite=Lax` already makes unnecessary
    but costs nothing to add.
    """
    session = read_session(request.cookies.get(SESSION_COOKIE))
    if not csrf_ok(session, request.headers.get("X-CSRF-Token")):
        raise HTTPException(status_code=403, detail="Missing or stale CSRF token.")

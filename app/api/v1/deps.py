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


def require_person(user: User | None = Depends(current_user)) -> User:
    """The signed-in person, or 401.

    A JSON 401 rather than the 303 the HTML pages use. `fetch` follows
    redirects, so a redirect here would hand the client a login page with a
    200 and no way to tell it apart from data.

    For what is the person's own -- their password, sessions, email settings,
    their account -- never the business they read.
    """
    if user is None:
        raise HTTPException(status_code=401, detail="Not signed in.")
    return user


def require_api_user(request: Request, person: User = Depends(require_person)) -> User:
    """The business this person reads: their team owner's, or their own.

    Every route about the business -- the feed, the profile, competitors,
    costs -- takes this. A team member is resolved to the owner's account
    (app/users/teams.py), and the person is kept on `request.state.person`
    so a change can be written to the audit log under who really made it.
    """
    from app.users.teams import business_of

    request.state.person = person
    return business_of(person)


def person_of(request: Request, fallback: User) -> User:
    """Who is really asking, for the audit log."""
    return getattr(request.state, "person", None) or fallback


def client_ip(request: Request) -> str:
    """Where the request came from, for counting.

    `request.client.host` is the peer, which behind a reverse proxy is the
    proxy. Uvicorn rewrites it from X-Forwarded-For when started with
    `--proxy-headers` and a trusted proxy address, which the Dockerfile
    does; the header is never read here directly, because a client can
    write anything into it.
    """
    return request.client.host if request.client else "unknown"


def require_llm_budget(user: User = Depends(require_api_user)) -> User:
    """A route that spends a model call, counted per reader per day.

    The providers' allowances are shared by every reader. One account
    pressing a button in a loop would spend the day's quota for all of
    them, and the routes behind this already cache their answers, so an
    honest reader is nowhere near the ceiling.
    """
    from app import ratelimit

    if not ratelimit.MODEL_CALLS_BY_USER.allow(f"user:{user.id}"):
        raise HTTPException(
            status_code=429,
            detail="You have asked for as many analyses as one day allows. Try again tomorrow.",
        )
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

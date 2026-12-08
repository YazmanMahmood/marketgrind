"""Pages reachable without signing in.

Only unsubscribe, for now. It has to work for somebody who is not logged in,
on a device they have never used, possibly years after the email was sent --
so the signed token in the link is the whole of the authentication.

Two details that are easy to get wrong and expensive to get wrong:

**A GET never unsubscribes anybody.** Mail scanners, link checkers and some
corporate security products fetch every URL in a message before the reader
sees it. If the GET performed the action, those readers would be
unsubscribed by their own employer's spam filter. So GET shows a page with a
button, and the button posts.

**The POST has no CSRF token.** It cannot: the reader has no session. The
signed token is the credential, and the worst a forged request can achieve is
to unsubscribe somebody from email they can resubscribe to -- which is also
exactly what RFC 8058 one-click unsubscribe requires, since the mail provider
posts to this URL on the reader's behalf with no session at all.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from sqlalchemy.orm import Session

from app.alerts.send import suppress
from app.alerts.tokens import (
    PREFERENCES_MAX_AGE_SECONDS,
    PURPOSE_PREFERENCES,
    PURPOSE_UNSUBSCRIBE,
    read_token,
)
from app.db import get_db
from app.logging import get_logger
from app.models.user import User
from app.web.forms import read_form
from app.web.templates import templates

from fastapi import Depends

log = get_logger("public")
router = APIRouter(tags=["public"], include_in_schema=False)


def _user_from(token: str | None, purpose: str, db: Session, max_age: int | None = None):
    user_id = read_token(token, purpose, max_age=max_age)
    if user_id is None:
        return None
    return db.get(User, user_id)


def _page(request: Request, **context) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "unsubscribe.html",
        {"user": None, "csrf_token": "", "active": None, **context},
    )


@router.get("/unsubscribe", response_class=HTMLResponse)
def unsubscribe_form(
    request: Request,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Ask first. A link in an email may have been fetched by a machine."""
    user = _user_from(request.query_params.get("t"), PURPOSE_UNSUBSCRIBE, db)

    if user is None:
        return _page(
            request,
            state="bad-link",
            heading="That link did not work",
            message="It may have been copied incompletely. Sign in and change your email "
            "settings there, or reply to any alert and we will sort it out.",
        )

    if user.email_suppressed_at:
        return _page(
            request,
            state="already",
            heading="You are already unsubscribed",
            message="We are not sending you alerts. Nothing further to do.",
            email=user.email,
        )

    return _page(
        request,
        state="confirm",
        heading="Stop sending these emails?",
        message="You will keep your account and can still sign in to read alerts on the site. "
        "We just stop emailing you.",
        email=user.email,
        token=request.query_params.get("t", ""),
    )


@router.post("/unsubscribe")
async def unsubscribe(request: Request, db: Session = Depends(get_db)):
    """Do it.

    Accepts the token from the query string or the form, because a mail
    provider performing a one-click unsubscribe posts to the URL as given and
    sends its own body.
    """
    token = request.query_params.get("t")
    if not token:
        form = await read_form(request)
        token = str(form.get("t", "")) or None

    user = _user_from(token, PURPOSE_UNSUBSCRIBE, db)

    # One-click unsubscribe from a mail provider: answer in plain text, since
    # nothing is going to render a page.
    one_click = "text/html" not in (request.headers.get("accept") or "")

    if user is None:
        log.info("unsubscribe attempted with an unusable token")
        if one_click:
            return PlainTextResponse("link not recognised", status_code=400)
        return _page(
            request,
            state="bad-link",
            heading="That link did not work",
            message="It may have been copied incompletely. Sign in and change your email "
            "settings there.",
        )

    if not user.email_suppressed_at:
        suppress(db, user, "unsubscribed")

    if one_click:
        return PlainTextResponse("unsubscribed")

    return _page(
        request,
        state="done",
        heading="Done — we have stopped emailing you",
        message="Your account is untouched. You can still sign in and read your alerts on "
        "the site, and turn email back on in settings whenever you want.",
        email=user.email,
    )


@router.get("/settings/email", response_class=HTMLResponse)
def email_preferences(
    request: Request,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """The "change what you get" link that goes out in every email.

    The settings page it points people at now exists, so this says so rather
    than apologising for a page that was unbuilt. It stays here, server-side
    and outside the sign-in, because the link has to work for somebody who is
    not logged in on a device they have never used -- the signed token is the
    whole of the authentication, exactly as it is for unsubscribe.
    """
    user = _user_from(
        request.query_params.get("t"),
        PURPOSE_PREFERENCES,
        db,
        max_age=PREFERENCES_MAX_AGE_SECONDS,
    )

    if user is None:
        return _page(
            request,
            state="bad-link",
            heading="That link has expired",
            message="Settings links stop working after two weeks. Sign in to change your "
            "email settings.",
        )

    return _page(
        request,
        state="preferences",
        heading="Email settings",
        message="Sign in to choose what you are sent and when. If you would rather "
        "stop the emails altogether, the link at the bottom of any alert does that "
        "without signing in.",
        email=user.email,
        token=request.query_params.get("t", ""),
    )

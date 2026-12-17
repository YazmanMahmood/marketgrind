"""The web application.

Serves three things on one origin:

  /api/v1    the JSON API the Next.js frontend talks to
  /admin     the admin portal, server-rendered
  /          the original Jinja application, still live

One origin is the point. The Next.js development server rewrites /api/* to
this application, and a reverse proxy does the same in production, so the
session cookie keeps working without CORS and without anything being exposed
to JavaScript. See docs/migration-audit.md.

The Jinja frontend is not removed while the replacement is being built.
"""

from __future__ import annotations

import datetime as dt
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.admin.routes import router as admin_router
from app.api.v1 import router as api_v1_router
from app.web.public import router as public_router
from app.config import get_settings
from app.db import check_connection
from app.logging import configure_logging, get_logger
from app.web.deps import NotLoggedIn
from app.web.templates import STATIC_DIR

settings = get_settings()
log = get_logger("app")

STARTED_AT = dt.datetime.now(dt.UTC)


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    log.info(
        "app starting",
        extra={"environment": settings.environment, "timezone": settings.timezone},
    )
    ok, error = check_connection()
    if ok:
        log.info("database reachable")
    else:
        # Deliberately not fatal. The app should come up and report itself
        # unhealthy, so Docker's healthcheck and the admin page can show you
        # *why* -- which is more useful than a container that exits instantly.
        log.error("database unreachable at startup", extra={"db_error": error})
    yield
    log.info("app stopping")


app = FastAPI(
    title="MarketGrind",
    description="Business disruption intelligence for Pakistani SMEs",
    version="0.1.0",
    lifespan=lifespan,
    # The interactive API docs are a development aid, not a public page.
    docs_url="/docs" if settings.environment == "development" else None,
    redoc_url=None,
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """The headers every response carries.

    Framing is refused outright: nothing here is meant to be embedded, and a
    page that can be framed can be clickjacked. Content types are not
    sniffed. The referrer is cut to the origin when leaving the site, so a
    link out of the feed does not tell the publisher which reader's page it
    came from. HSTS only in production, where there is a certificate to
    insist on; on localhost it would strand the browser on https.

    The content-security policy is deliberately modest: scripts and styles
    only from this origin (inline allowed, because the admin templates and
    the theme script use them), images from anywhere over https, and no
    framing. It blocks the injection that matters most -- a script tag
    pulled from another host -- without a nonce pipeline this codebase
    does not have yet.
    """
    response = await call_next(request)
    headers = response.headers
    headers.setdefault("X-Content-Type-Options", "nosniff")
    headers.setdefault("X-Frame-Options", "DENY")
    headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    # The two CDNs are what the admin templates load Tailwind, htmx and
    # Alpine from (app/templates); Tailwind's play build needs eval. Serving
    # those three files from /static would let both allowances go.
    headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' 'unsafe-eval' "
        "https://cdn.tailwindcss.com https://cdnjs.cloudflare.com; "
        "style-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com; "
        "img-src 'self' data: https:; font-src 'self' data:; connect-src 'self'; "
        "frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
    )
    if settings.environment == "production":
        headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


@app.exception_handler(NotLoggedIn)
async def not_logged_in(request: Request, exc: NotLoggedIn):
    """Send anyone without a session to the right login page.

    A redirect rather than a 403: the visitor is almost always an admin whose
    twelve-hour session has run out, and sending them somewhere useful is
    better than telling them off.
    """
    target = "/admin/login" if exc.admin else "/login"
    if exc.next_url and exc.next_url not in ("/", "/admin"):
        target = f"{target}?next={exc.next_url}"
    return RedirectResponse(target, status_code=303)


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# What this application serves, now that the customer frontend is Next:
#
#   api_v1_router  the JSON every page is built from
#   admin_router   the admin portal, still rendered server-side
#   public_router  unsubscribe and email preferences -- pages reached from
#                  inside an email, with no session and a signed token for
#                  authentication, which is why they cannot move behind a
#                  sign-in with everything else
#
# The customer pages that used to be here are gone; Next serves them. Nothing
# owns "/" any more, so ordering no longer matters the way it did.
#
# No CORS middleware, deliberately. Next rewrites /api/* to this application
# so the browser sees one origin -- which keeps SameSite=Lax working, keeps
# the session cookie HttpOnly, and means no bearer token is ever shipped to
# JavaScript. See docs/migration-audit.md.
app.include_router(api_v1_router)
app.include_router(admin_router)
app.include_router(public_router)

if settings.environment != "production":
    # The style guide is a development tool: it shows every component in the
    # design system so a page can be built without inventing new markup. It
    # is not served in production, where it would only be a surface.
    from app.web.styleguide import router as styleguide_router

    app.include_router(styleguide_router)


@app.get("/health", include_in_schema=False)
def health() -> JSONResponse:
    """Liveness and readiness, in one JSON object.

    Docker's HEALTHCHECK calls this. It is unauthenticated and deliberately
    says nothing sensitive -- no versions of dependencies, no error details,
    no counts. The full picture lives behind admin auth at /health/details,
    which arrives in Phase 4.
    """
    db_ok, _ = check_connection()
    status = "healthy" if db_ok else "down"
    if db_ok:
        # The one process that keeps answering when the worker has stopped
        # is this one, so the detector for a silent worker runs from here:
        # at most once in five minutes, and never in a way that fails the
        # health check itself.
        from app.incidents import run_from_health_check

        run_from_health_check()
    body = {
        "status": status,
        "checks": {"database": "ok" if db_ok else "failing"},
        "uptime_seconds": int((dt.datetime.now(dt.UTC) - STARTED_AT).total_seconds()),
        "time": dt.datetime.now(settings.tz).isoformat(),
    }
    return JSONResponse(body, status_code=200 if db_ok else 503)

"""The web application.

Mounts the admin portal (Phase 4). The user-facing pages arrive in Phase 7.
"""

from __future__ import annotations

import datetime as dt
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.admin.routes import router as admin_router
from app.users.routes import router as users_router
from app.web.public import router as public_router
from app.config import get_settings
from app.db import check_connection
from app.logging import configure_logging, get_logger
from app.web.deps import NeedsOnboarding, NotLoggedIn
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


@app.exception_handler(NeedsOnboarding)
async def needs_onboarding(request: Request, exc: NeedsOnboarding):
    """Signed in, but we do not yet know what their business is.

    The dashboard would be empty and they would have no way to fix it from
    there, so they go back to the question we have not asked yet.
    """
    return RedirectResponse("/welcome", status_code=303)


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

app.include_router(admin_router)
app.include_router(public_router)
# Last, because it owns "/" and its routes are the most general.
app.include_router(users_router)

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
    body = {
        "status": status,
        "checks": {"database": "ok" if db_ok else "failing"},
        "uptime_seconds": int((dt.datetime.now(dt.UTC) - STARTED_AT).total_seconds()),
        "time": dt.datetime.now(settings.tz).isoformat(),
    }
    return JSONResponse(body, status_code=200 if db_ok else 503)

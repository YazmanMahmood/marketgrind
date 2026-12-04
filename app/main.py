"""The web application.

Phase 0 gives it a health endpoint and nothing else. Routers for the user
pages (Phase 7) and the admin portal (Phase 4) get mounted here as they are
built.
"""

from __future__ import annotations

import datetime as dt
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.db import check_connection
from app.logging import configure_logging, get_logger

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

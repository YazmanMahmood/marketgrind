"""The admin portal's routes.

Forms are plain `application/x-www-form-urlencoded` and are read with
`await read_form(request)` rather than FastAPI's `Form(...)`. That is not
stylistic: `Form(...)` pulls in python-multipart, and nothing in this portal
uploads a file, so the dependency would be paid for nothing.

Every page is behind `require_admin`. A logged-in non-admin is treated
exactly like a stranger, so the portal is not confirmed to exist to someone
who guesses the URL.
"""

from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.admin import stats
from app.config import get_settings
from app.db import check_connection, get_db
from app.logging import get_logger
from app.models.content import Article
from app.models.enums import AnalysisStatus, Topic, Urgency
from app.models.monitoring import AuditLog
from app.models.source import Source
from app.models.user import User
from app.web.deps import (
    csrf_token_for,
    current_user,
    end_session,
    require_admin,
    start_session,
)
from app.web.security import csrf_ok, verify_password
from app.web.forms import read_form
from app.web.templates import templates

log = get_logger("admin")
router = APIRouter(prefix="/admin", tags=["admin"], include_in_schema=False)


def _page(request: Request, name: str, admin: User, active: str, **context) -> HTMLResponse:
    """Render an admin page with the context every template expects."""
    return templates.TemplateResponse(
        request,
        f"admin/{name}.html",
        {
            "admin": admin,
            "active": active,
            "csrf_token": csrf_token_for(request),
            "message": request.query_params.get("msg"),
            **context,
        },
    )


# -- login -------------------------------------------------------------------


@router.get("/login", response_class=HTMLResponse)
def login_form(request: Request, user: User | None = Depends(current_user)) -> HTMLResponse:
    if user is not None and user.is_admin:
        return RedirectResponse("/admin", status_code=303)
    return templates.TemplateResponse(
        request,
        "admin/login.html",
        {"error": None, "next": request.query_params.get("next", "/admin")},
    )


@router.post("/login")
async def login(request: Request, db: Session = Depends(get_db)):
    form = await read_form(request)
    email = str(form.get("email", "")).strip().lower()
    password = str(form.get("password", ""))
    next_url = str(form.get("next", "/admin")) or "/admin"

    user = db.scalars(select(User).where(User.email == email)).first()

    # The same message and the same work either way. Telling a stranger that
    # an address exists but the password was wrong is a free gift to them.
    ok = user is not None and user.is_active and user.is_admin
    ok = verify_password(password, user.password_hash) if ok else False

    if not ok:
        log.warning("admin login refused", extra={"email_domain": email.rpartition("@")[2]})
        return templates.TemplateResponse(
            request,
            "admin/login.html",
            {"error": "Those details were not accepted.", "next": next_url},
            status_code=401,
        )

    # `next` is only ever used to return somebody to a page inside the portal.
    # Anything else is an open redirect, so it is refused outright.
    if next_url != "/admin" and not next_url.startswith("/admin/"):
        next_url = "/admin"

    response = RedirectResponse(next_url, status_code=303)
    start_session(request, response, db, user)
    log.info("admin signed in", extra={"user_id": user.id})
    return response


@router.post("/logout")
async def logout(request: Request, db: Session = Depends(get_db)):
    # Checked like every other form: a forged cross-site post that signs an
    # admin out is a nuisance rather than a breach, but the token is already
    # in the form and costs nothing to require.
    form = await read_form(request)
    if not csrf_ok(_session(request), str(form.get("csrf_token", ""))):
        return RedirectResponse("/admin", status_code=303)
    response = RedirectResponse("/admin/login", status_code=303)
    end_session(request, response, db)
    return response


# -- overview ----------------------------------------------------------------


@router.get("", response_class=HTMLResponse)
@router.get("/", response_class=HTMLResponse)
def overview(
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    db_ok, db_error = check_connection()
    return _page(
        request,
        "overview",
        admin,
        "overview",
        db_ok=db_ok,
        db_error=db_error,
        worker=stats.worker_health(db),
        jobs=stats.job_health(db),
        sources=stats.source_counts(db),
        pipeline=stats.pipeline_summary(db, hours=24),
        llm=stats.llm_summary(db, hours=24),
        quality=stats.analysis_quality(db, days=7),
        topics=stats.topic_breakdown(db, days=7),
        incidents=stats.open_incidents(db),
        groq_configured=bool(get_settings().groq_api_key.get_secret_value()),
        groq_model=get_settings().groq_model,
    )


# -- health ------------------------------------------------------------------


@router.get("/health", response_class=HTMLResponse)
def health(
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    settings = get_settings()
    db_ok, db_error = check_connection()
    return _page(
        request,
        "health",
        admin,
        "health",
        db_ok=db_ok,
        db_error=db_error,
        worker=stats.worker_health(db),
        jobs=stats.job_health(db),
        incidents=stats.open_incidents(db),
        silent=stats.silent_sources(db),
        environment=settings.environment,
        timezone=settings.timezone,
        email_provider=settings.email_provider,
        groq_configured=bool(settings.groq_api_key.get_secret_value()),
        groq_model=settings.groq_model,
    )


@router.post("/health/test-groq")
async def test_groq(
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """The 'Test Groq now' button. One real call, recorded like any other."""
    from app.analysis.groq_client import GroqClient, GroqNotConfigured

    form = await read_form(request)
    if not csrf_ok(_session(request), str(form.get("csrf_token", ""))):
        return RedirectResponse("/admin/health?msg=That+form+had+expired.", status_code=303)

    try:
        result = GroqClient().health_check()
    except GroqNotConfigured:
        return RedirectResponse(
            "/admin/health?msg=GROQ_API_KEY+is+not+set.", status_code=303
        )

    db.add_all(result.log_rows())
    db.commit()

    if result.ok:
        message = f"Groq answered in {result.latency_ms} ms."
    elif result.rate_limited:
        message = "Rate limited. The key works; Groq is asking us to slow down."
    else:
        message = f"Failed: {(result.error or 'no reason given')[:120]}"
    return RedirectResponse(f"/admin/health?msg={message}", status_code=303)


# -- sources -----------------------------------------------------------------


@router.get("/sources", response_class=HTMLResponse)
def sources(
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    return _page(
        request,
        "sources",
        admin,
        "sources",
        sources=stats.sources_with_health(db),
        counts=stats.source_counts(db),
        silent=stats.silent_sources(db),
    )


@router.get("/sources/{source_id}", response_class=HTMLResponse)
def source_detail(
    source_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    source = db.get(Source, source_id)
    if source is None:
        return RedirectResponse("/admin/sources?msg=No+such+source.", status_code=303)
    return _page(
        request,
        "source_detail",
        admin,
        "sources",
        source=source,
        fetches=stats.recent_fetches(db, source_id),
    )


@router.post("/sources/{source_id}/toggle")
async def toggle_source(
    source_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Turn a source on or off.

    The change is made in the database, not in sources.yaml. The YAML is the
    source of truth for *configuration*; whether a source is currently worth
    collecting is operational, and an admin must be able to switch off a
    misbehaving publisher at two in the morning without editing a file and
    redeploying.
    """
    form = await read_form(request)
    if not csrf_ok(_session(request), str(form.get("csrf_token", ""))):
        return RedirectResponse("/admin/sources?msg=That+form+had+expired.", status_code=303)

    source = db.get(Source, source_id)
    if source is None:
        return RedirectResponse("/admin/sources?msg=No+such+source.", status_code=303)

    # Set the override rather than `enabled`: sync_sources overwrites every
    # configuration field from the file on each run, so a change to `enabled`
    # would survive about fifteen minutes.
    was = source.collecting
    source.enabled_override = not was
    _audit(
        db,
        request,
        admin,
        action="source.disabled" if was else "source.enabled",
        entity_type="source",
        entity_id=source.id,
        before={"slug": source.slug, "enabled": was},
        after={"slug": source.slug, "enabled": source.collecting, "from_file": source.enabled},
    )
    db.commit()
    state = "enabled" if source.collecting else "disabled"
    return RedirectResponse(f"/admin/sources?msg={source.name}+{state}.", status_code=303)


# -- pipeline ----------------------------------------------------------------


@router.get("/pipeline", response_class=HTMLResponse)
def pipeline(
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    hours = _int_param(request, "hours", 24, 1, 720)
    return _page(
        request,
        "pipeline",
        admin,
        "pipeline",
        summary=stats.pipeline_summary(db, hours=hours),
        coverage=stats.body_coverage(db, days=7),
        runs=stats.recent_runs(db),
        quality=stats.analysis_quality(db, days=7),
        topics=stats.topic_breakdown(db, days=7),
        hours=hours,
    )


# -- Groq --------------------------------------------------------------------


@router.get("/llm", response_class=HTMLResponse)
def llm(
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    hours = _int_param(request, "hours", 24, 1, 720)
    return _page(
        request,
        "llm",
        admin,
        "llm",
        summary=stats.llm_summary(db, hours=hours),
        failures=stats.llm_failures(db),
        by_hour=stats.llm_calls_by_hour(db, hours=min(hours, 72)),
        hours=hours,
        groq_model=get_settings().groq_model,
        providers=_llm_providers(),
        search=_search_ledger(db),
    )


def _search_ledger(db: Session) -> dict:
    """This month's web-search credits, for the LLM page."""
    from app.sources import websearch

    return websearch.ledger(db)


def _llm_providers() -> dict:
    """Which model answers which task, and on what tier. Imported here
    rather than at the top: `app.analysis.llm` pulls in both clients."""
    from app.analysis import llm

    return llm.describe()


# -- translation -------------------------------------------------------------


@router.get("/translations", response_class=HTMLResponse)
def translations(
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    return _page(
        request,
        "translations",
        admin,
        "translations",
        summary=stats.translation_summary(db),
        rows=stats.recent_translations(db),
    )


# -- articles ----------------------------------------------------------------


@router.get("/articles", response_class=HTMLResponse)
def articles(
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    params = request.query_params
    relevant = params.get("relevant")
    page_size = 50
    offset = _int_param(request, "offset", 0, 0, 1_000_000)

    rows, total = stats.browse_articles(
        db,
        status=params.get("status") or None,
        topic=params.get("topic") or None,
        relevant=None if relevant in (None, "") else relevant == "yes",
        source_id=_int_param(request, "source_id", 0, 0, 10**9) or None,
        search=params.get("q") or None,
        limit=page_size,
        offset=offset,
    )
    return _page(
        request,
        "articles",
        admin,
        "articles",
        articles=rows,
        total=total,
        offset=offset,
        page_size=page_size,
        topics=list(Topic),
        statuses=list(AnalysisStatus),
        filters={
            "status": params.get("status", ""),
            "topic": params.get("topic", ""),
            "relevant": relevant or "",
            "q": params.get("q", ""),
        },
    )


@router.get("/articles/{article_id}", response_class=HTMLResponse)
def article_detail(
    article_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    article = db.get(Article, article_id)
    if article is None:
        return RedirectResponse("/admin/articles?msg=No+such+article.", status_code=303)

    return _page(
        request,
        "article_detail",
        admin,
        "articles",
        article=article,
        topics=list(Topic),
        urgencies=list(Urgency),
        llm_calls=_calls_for(db, article_id),
    )


@router.post("/articles/{article_id}/override")
async def override_article(
    article_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Record an admin's correction of the model's judgement.

    The correction goes into its own columns rather than overwriting what the
    model said. Keeping both is what makes the override *rate* measurable,
    and that rate is the best cheap proxy we have for how accurate the model
    is being. Overwriting would destroy the only evidence we have.
    """
    form = await read_form(request)
    if not csrf_ok(_session(request), str(form.get("csrf_token", ""))):
        return RedirectResponse(
            f"/admin/articles/{article_id}?msg=That+form+had+expired.", status_code=303
        )

    article = db.get(Article, article_id)
    if article is None:
        return RedirectResponse("/admin/articles?msg=No+such+article.", status_code=303)

    before = {
        "topic": article.effective_topic.value if article.effective_topic else None,
        "urgency": article.effective_urgency.value if article.effective_urgency else None,
        "relevant": article.effective_relevant,
    }

    article.override_topic = _enum_or_none(form.get("topic"), Topic)
    article.override_urgency = _enum_or_none(form.get("urgency"), Urgency)

    relevant = str(form.get("relevant", ""))
    article.override_relevant = None if relevant == "" else relevant == "yes"

    summary = str(form.get("summary", "")).strip()
    article.override_summary = summary or None
    note = str(form.get("note", "")).strip()
    article.override_note = note or None

    touched = any(
        value is not None
        for value in (
            article.override_topic,
            article.override_urgency,
            article.override_relevant,
            article.override_summary,
            article.override_note,
        )
    )
    article.overridden_by_admin = touched
    article.overridden_at = dt.datetime.now(dt.UTC) if touched else None

    _audit(
        db,
        request,
        admin,
        action="article.override" if touched else "article.override_cleared",
        entity_type="article",
        entity_id=article.id,
        before=before,
        after={
            "topic": article.effective_topic.value if article.effective_topic else None,
            "urgency": article.effective_urgency.value if article.effective_urgency else None,
            "relevant": article.effective_relevant,
            "note": note or None,
        },
    )
    db.commit()

    message = "Correction saved." if touched else "Correction cleared."
    return RedirectResponse(f"/admin/articles/{article_id}?msg={message}", status_code=303)


@router.post("/articles/{article_id}/requeue")
async def requeue_article(
    article_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Send an article back for analysis, after a prompt change for instance."""
    form = await read_form(request)
    if not csrf_ok(_session(request), str(form.get("csrf_token", ""))):
        return RedirectResponse(
            f"/admin/articles/{article_id}?msg=That+form+had+expired.", status_code=303
        )

    article = db.get(Article, article_id)
    if article is None:
        return RedirectResponse("/admin/articles?msg=No+such+article.", status_code=303)

    article.analysis_status = AnalysisStatus.PENDING
    article.analysis_attempts = 0
    article.prefilter_reason = None
    _audit(
        db,
        request,
        admin,
        action="article.requeued",
        entity_type="article",
        entity_id=article.id,
    )
    db.commit()
    return RedirectResponse(
        f"/admin/articles/{article_id}?msg=Queued+for+re-analysis.", status_code=303
    )


# -- the impact estimator ----------------------------------------------------


@router.get("/coefficients", response_class=HTMLResponse)
def coefficients(
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """The dials the Business Impact Estimator multiplies by.

    The whole reason this page exists: these numbers are working assumptions,
    not measurements, and the person who learns they are wrong will be an
    operator reading estimates six months from now -- not whoever wrote the
    formulas. They must be able to correct one without a deployment.
    """
    return _page(
        request,
        "coefficients",
        admin,
        "coefficients",
        rows=stats.impact_coefficients(db),
        missing=stats.missing_coefficients(db),
        summary=stats.estimate_summary(db, days=7),
    )


@router.post("/coefficients/{coefficient_id}")
async def save_coefficient(
    coefficient_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Retune one dial.

    The old value goes into the audit log, and every estimate already written
    keeps the values it was made with -- `impact_estimates.coefficients_used`
    is a copy, not a reference. So editing this changes what happens next and
    cannot quietly rewrite what a user was told last week.
    """
    from app.models.impact import ImpactCoefficient

    form = await read_form(request)
    if not csrf_ok(_session(request), str(form.get("csrf_token", ""))):
        return RedirectResponse(
            "/admin/coefficients?msg=That+form+had+expired.", status_code=303
        )

    coefficient = db.get(ImpactCoefficient, coefficient_id)
    if coefficient is None:
        return RedirectResponse("/admin/coefficients?msg=No+such+dial.", status_code=303)

    low = _number(form.get("value_low"))
    high = _number(form.get("value_high"))
    if low is None or high is None:
        return RedirectResponse(
            "/admin/coefficients?msg=Both+ends+have+to+be+numbers.", status_code=303
        )
    if low > high:
        # Swapped rather than refused: somebody who typed them the wrong way
        # round meant the range, and the formulas order their bands anyway.
        low, high = high, low

    before = {"low": float(coefficient.value_low), "high": float(coefficient.value_high)}
    coefficient.value_low = low
    coefficient.value_high = high
    note = str(form.get("source_note", "")).strip()
    if note:
        coefficient.source_note = note
    coefficient.updated_by_user_id = admin.id
    coefficient.updated_by_at = dt.datetime.now(dt.UTC)

    _audit(
        db,
        request,
        admin,
        action="coefficient.retuned",
        entity_type="impact_coefficient",
        entity_id=coefficient.id,
        before=before,
        after={
            "low": low,
            "high": high,
            "topic": coefficient.topic.value,
            "key": coefficient.key,
            "industry": coefficient.industry,
        },
    )
    db.commit()
    return RedirectResponse(
        f"/admin/coefficients?msg={coefficient.key}+saved.+Estimates+from+now+on+use+it.",
        status_code=303,
    )


# -- helpers -----------------------------------------------------------------


def _audit(
    db: Session,
    request: Request,
    admin: User,
    *,
    action: str,
    entity_type: str,
    entity_id: int | str | None = None,
    before: dict | None = None,
    after: dict | None = None,
) -> None:
    """Write one row to audit_log.

    Every change an admin makes through the portal goes through here. Who,
    what, when, and what it was before -- so a correction can be understood
    months later by someone who was not in the room.
    """
    db.add(
        AuditLog(
            user_id=admin.id,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            before=before,
            after=after,
            ip_address=request.client.host if request.client else None,
            occurred_at=dt.datetime.now(dt.UTC),
        )
    )


def _session(request: Request) -> dict | None:
    from app.web.security import SESSION_COOKIE, read_session

    return read_session(request.cookies.get(SESSION_COOKIE))


def _int_param(request: Request, name: str, default: int, low: int, high: int) -> int:
    """A query parameter as a bounded integer.

    Bounded because these go straight into a time window or an OFFSET, and
    `?hours=999999999` on an admin page is a slow query waiting to happen.
    """
    try:
        value = int(request.query_params.get(name, default))
    except (TypeError, ValueError):
        return default
    return max(low, min(high, value))


def _number(value) -> float | None:
    """A float from a form field, or None when it was not one."""
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def _enum_or_none(value, enum_cls):
    if not value:
        return None
    try:
        return enum_cls(str(value))
    except ValueError:
        return None


def _calls_for(db: Session, article_id: int):
    from sqlalchemy import desc

    from app.models.monitoring import LlmCallLog

    return list(
        db.scalars(
            select(LlmCallLog)
            .where(LlmCallLog.article_id == article_id)
            .order_by(desc(LlmCallLog.started_at))
            .limit(10)
        )
    )

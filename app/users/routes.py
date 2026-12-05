"""The pages a customer sees.

Forms are plain urlencoded, read with `await read_form(request)`, for the reason
given in the admin routes: `Form(...)` would pull in python-multipart and
nothing here uploads a file.

Every state-changing POST checks a CSRF token against the session. The one
exception is registration, which has no session yet — and nothing an attacker
could usefully forge, since the worst outcome is an account they already
control the inbox for.
"""

from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.impact import engine as impact
from app.logging import get_logger
from app.models.enums import (
    BusinessSize,
    BusinessType,
    RevenueRange,
    Topic,
    Urgency,
    WatchStatus,
)
from app.models.user import (
    BusinessProfile,
    TrackedCompany,
    User,
    UserCity,
    UserTopic,
)
from app.business.industries import INDUSTRIES as INDUSTRY_TABLE
from app.business import assistant, profiler
from app.competitors import discovery, timeline
from app.business.industries import industry_by_slug
from app.sources.normalize import normalize_company
from app.users import feed, overview
from app.web import sessions
from app.web.deps import (
    csrf_token_for,
    current_user,
    end_session,
    require_onboarded,
    require_user,
    session_id_of,
    start_session,
)
from app.web.security import csrf_ok, hash_password, verify_password
from app.web.forms import read_form
from app.web.templates import templates

log = get_logger("users")
router = APIRouter(tags=["app"], include_in_schema=False)

#: Short enough that nobody gives up, long enough to be worth having. NIST
#: stopped recommending character-class rules years ago -- length is what
#: matters, and a rule demanding a symbol just produces "Password1!".
MIN_PASSWORD_LENGTH = 12

#: Industries offered at onboarding. The list now lives in
#: app/business/industries.py, because the choice has to carry more than a
#: label: each one brings the commodities that trade depends on, the topics
#: that move its costs, and the operations questions worth asking. A bare list
#: of strings was why answering the industry question bought the user nothing.
#:
#: Kept as a module-level name because the settings page and the tests both
#: import it.
INDUSTRIES = [industry.slug for industry in INDUSTRY_TABLE]

#: Offered as checkboxes at onboarding, and editable afterwards. Free text as
#: well, because somebody in Hub or Nooriabad should not have to pick Karachi.
COMMON_CITIES = [
    "Karachi",
    "Lahore",
    "Faisalabad",
    "Rawalpindi",
    "Islamabad",
    "Gujranwala",
    "Multan",
    "Sialkot",
    "Peshawar",
    "Quetta",
    "Hyderabad",
    "Sukkur",
]


def _page(request: Request, name: str, user: User | None, active: str | None = None, **context):
    return templates.TemplateResponse(
        request,
        name,
        {
            "user": user,
            "active": active,
            "csrf_token": csrf_token_for(request),
            "flash": request.query_params.get("msg"),
            "flash_tone": request.query_params.get("tone", "info"),
            **context,
        },
    )


async def _checked_form(request: Request):
    """The form, or None if its CSRF token does not match the session.

    Returns Starlette's FormData rather than a dict, because a checkbox group
    arrives as a repeated key and a dict would keep only the last one --
    silently turning "I follow six topics" into "I follow one".
    """
    from app.web.security import SESSION_COOKIE, read_session

    form = await read_form(request)
    session = read_session(request.cookies.get(SESSION_COOKIE))
    if not csrf_ok(session, str(form.get("csrf_token", ""))):
        return None
    return form


# -- landing -----------------------------------------------------------------


@router.get("/", response_class=HTMLResponse)
def home(request: Request, user: User | None = Depends(current_user)):
    if user is not None:
        return RedirectResponse("/dashboard", status_code=303)
    return _page(request, "marketing/home.html", None)


# -- registration ------------------------------------------------------------


@router.get("/register", response_class=HTMLResponse)
def register_form(request: Request, user: User | None = Depends(current_user)):
    if user is not None:
        return RedirectResponse("/dashboard", status_code=303)
    return _page(request, "auth/register.html", None, errors={}, values={})


@router.post("/register")
async def register(request: Request, db: Session = Depends(get_db)):
    form = dict(await read_form(request))
    values = {
        "full_name": str(form.get("full_name", "")).strip(),
        "company_name": str(form.get("company_name", "")).strip(),
        "email": str(form.get("email", "")).strip().lower(),
        "phone": str(form.get("phone", "")).strip(),
    }
    password = str(form.get("password", ""))

    errors: dict[str, str] = {}
    if not values["full_name"]:
        errors["full_name"] = "We need a name to address you by."
    if "@" not in values["email"] or "." not in values["email"].rsplit("@", 1)[-1]:
        errors["email"] = "That does not look like an email address."
    if len(password) < MIN_PASSWORD_LENGTH:
        errors["password"] = f"At least {MIN_PASSWORD_LENGTH} characters, please."

    if not errors and db.scalars(select(User).where(User.email == values["email"])).first():
        # Said plainly. Hiding it would be security theatre: the sign-in page
        # and the password reset page both reveal the same thing, and the cost
        # is a person who cannot work out why registration silently failed.
        errors["email"] = "There is already an account with this address. Sign in instead."

    if errors:
        return _page(
            request, "auth/register.html", None, errors=errors, values=values
        )

    user = User(
        email=values["email"],
        full_name=values["full_name"],
        company_name=values["company_name"] or None,
        phone=values["phone"] or None,
        password_hash=hash_password(password),
    )
    db.add(user)
    db.commit()

    response = RedirectResponse("/welcome", status_code=303)
    start_session(request, response, db, user)
    log.info("account created", extra={"user_id": user.id})
    return response


# -- sign in and out ---------------------------------------------------------


@router.get("/login", response_class=HTMLResponse)
def login_form(request: Request, user: User | None = Depends(current_user)):
    if user is not None:
        return RedirectResponse("/dashboard", status_code=303)
    return _page(
        request,
        "auth/login.html",
        None,
        error=None,
        next=request.query_params.get("next", "/dashboard"),
    )


@router.post("/login")
async def login(request: Request, db: Session = Depends(get_db)):
    form = dict(await read_form(request))
    email = str(form.get("email", "")).strip().lower()
    password = str(form.get("password", ""))
    next_url = str(form.get("next", "/dashboard")) or "/dashboard"

    user = db.scalars(select(User).where(User.email == email)).first()
    ok = bool(user and user.is_active) and verify_password(password, user.password_hash)

    if not ok:
        log.info("sign-in refused", extra={"email_domain": email.rpartition("@")[2]})
        return _page(
            request,
            "auth/login.html",
            None,
            error="Those details were not accepted.",
            next=next_url,
        )

    response = RedirectResponse(safe_next(next_url), status_code=303)
    start_session(request, response, db, user)
    return response


@router.post("/logout")
async def logout(request: Request, db: Session = Depends(get_db)):
    response = RedirectResponse("/?msg=Signed+out.", status_code=303)
    end_session(request, response, db)
    return response


# -- onboarding --------------------------------------------------------------


@router.get("/welcome", response_class=HTMLResponse)
def welcome(request: Request, user: User = Depends(require_user)):
    """One page, not a wizard.

    A five-step wizard loses people. Everything we need fits on one screen,
    the answers are all optional except the industry, and it can be changed
    afterwards in settings -- which the page says, because the thing that
    stops people filling a form in is fear of getting it wrong.
    """
    if user.profile and user.profile.onboarding_completed_at:
        return RedirectResponse("/dashboard", status_code=303)

    return _page(
        request,
        "onboarding.html",
        user,
        industries=INDUSTRY_TABLE,
        cities=COMMON_CITIES,
        topics=list(Topic),
        sizes=list(BusinessSize),
        types=list(BusinessType),
        revenues=list(RevenueRange),
        errors={},
        profile=user.profile,
    )


@router.post("/welcome")
async def save_onboarding(request: Request, user: User = Depends(require_user),
                          db: Session = Depends(get_db)):
    form = await _checked_form(request)
    if form is None:
        return RedirectResponse("/welcome?msg=That+form+had+expired.&tone=warning", status_code=303)

    industry = str(form.get("industry", "")).strip()
    if not industry:
        return _page(
            request,
            "onboarding.html",
            user,
            industries=INDUSTRY_TABLE,
            cities=COMMON_CITIES,
            topics=list(Topic),
            sizes=list(BusinessSize),
            types=list(BusinessType),
            revenues=list(RevenueRange),
            errors={"industry": "Pick the closest one. You can change it later."},
            profile=user.profile,
        )

    profile = user.profile or BusinessProfile(user_id=user.id)
    _save_identity(profile, form, industry)
    profile.size = _enum(form.get("size"), BusinessSize, BusinessSize.SMALL)
    profile.revenue_range = _enum(form.get("revenue_range"), RevenueRange, RevenueRange.UNDISCLOSED)
    profile.onboarding_completed_at = dt.datetime.now(dt.UTC)
    if profile.id is None:
        db.add(profile)

    # Nothing ticked is not the same as nothing wanted. Somebody who told us
    # they run a haulage firm has already said a great deal about what matters
    # to them, so the industry's own topics stand in until they say otherwise
    # -- otherwise a finished form earns an empty dashboard, which is the
    # worst first week this product could offer.
    chosen = request_list(form, "topics")
    if not chosen:
        chosen = [topic.value for topic in industry_by_slug(industry).topics]

    _replace_topics(db, user, chosen)
    _replace_cities(
        db,
        user,
        request_list(form, "cities")
        + _split(form.get("other_cities"))
        + _split(form.get("primary_city")),
    )
    _add_companies(db, user, _split(form.get("companies")))

    db.commit()
    log.info("onboarding finished", extra={"user_id": user.id, "industry": industry})

    # Propose some competitors now that we know what they do. They arrive as
    # questions on the competitors page, not as a watchlist -- and a failure
    # here must never block somebody finishing registration, which is why
    # `refresh` swallows a missing key and returns zero.
    try:
        discovery.refresh(db, user)
    except Exception as exc:  # noqa: BLE001 - discovery is a help, not a gate
        log.warning(
            "competitor discovery failed at onboarding",
            extra={"user_id": user.id, "detail": f"{type(exc).__name__}: {exc}"[:200]},
        )

    return RedirectResponse(
        "/dashboard?msg=You+are+set+up.+Alerts+will+start+arriving.&tone=success",
        status_code=303,
    )


# -- the dashboard -----------------------------------------------------------


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard(
    request: Request,
    user: User = Depends(require_onboarded),
    db: Session = Depends(get_db),
):
    return _page(
        request,
        "dashboard.html",
        user,
        "dashboard",
        overview=overview.build(db, user),
        greeting=feed.greeting(),
        unread=feed.unread_count(db, user),
    )


# -- alerts ------------------------------------------------------------------


@router.get("/alerts", response_class=HTMLResponse)
def alerts(
    request: Request,
    user: User = Depends(require_onboarded),
    db: Session = Depends(get_db),
):
    params = request.query_params
    offset = _int(params.get("offset"), 0, 0, 100_000)

    items, total = feed.browse(
        db,
        user,
        topic=params.get("topic") or None,
        urgency=params.get("urgency") or None,
        unread_only=params.get("unread") == "1",
        bookmarked_only=params.get("saved") == "1",
        search=params.get("q") or None,
        offset=offset,
    )

    return _page(
        request,
        "alerts.html",
        user,
        "alerts",
        items=items,
        total=total,
        offset=offset,
        page_size=feed.PAGE_SIZE,
        topics=list(Topic),
        urgencies=list(Urgency),
        filters={
            "topic": params.get("topic", ""),
            "urgency": params.get("urgency", ""),
            "unread": params.get("unread", ""),
            "saved": params.get("saved", ""),
            "q": params.get("q", ""),
        },
    )


@router.get("/alerts/{article_id}", response_class=HTMLResponse)
def alert_detail(
    article_id: int,
    request: Request,
    user: User = Depends(require_onboarded),
    db: Session = Depends(get_db),
):
    item = feed.one(db, user, article_id)
    if item is None:
        # The same answer as for an id that never existed, so the feed cannot
        # be used to find out what other people were sent.
        return _page(request, "not_found.html", user, "alerts", status_code=404)

    feed.mark_read(db, item)

    # Computed here rather than only on the worker, for two reasons: the
    # worker may not have reached this article yet, and the user may have
    # edited their profile since it did -- in which case a stored estimate
    # that contradicts the profile they are looking at would be worse than
    # none. `estimate_for` returns the stored row when it is still valid and
    # works it out again when it is not.
    estimate = (
        impact.estimate_for(db, user, item.article)
        if impact.quantifiable(item.article.effective_topic)
        else None
    )
    return _page(request, "alert_detail.html", user, "alerts", item=item, estimate=estimate)


@router.post("/alerts/{article_id}/save")
async def toggle_save(
    article_id: int,
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    form = await _checked_form(request)
    if form is None:
        return RedirectResponse(f"/alerts/{article_id}", status_code=303)

    item = feed.one(db, user, article_id)
    if item is None:
        return RedirectResponse("/alerts", status_code=303)

    saved = feed.toggle_bookmark(db, item)
    message = "Saved." if saved else "Removed from saved."
    return RedirectResponse(f"/alerts/{article_id}?msg={message}", status_code=303)


# -- companies ---------------------------------------------------------------


@router.get("/companies", response_class=HTMLResponse)
def companies(
    request: Request,
    user: User = Depends(require_onboarded),
    db: Session = Depends(get_db),
):
    from app.config import get_settings

    return _page(
        request,
        "companies.html",
        user,
        "companies",
        companies=timeline.summary_rows(db, user),
        suggestions=discovery.pending(db, user),
        developments=timeline.recent_for_user(db, user),
        groq_ready=bool(get_settings().groq_api_key.get_secret_value()),
    )


@router.get("/companies/{company_id}", response_class=HTMLResponse)
def company_detail(
    company_id: int,
    request: Request,
    user: User = Depends(require_onboarded),
    db: Session = Depends(get_db),
):
    """One company, and what the news has said about it."""
    company = _own_company(db, user, company_id)
    if company is None:
        # The same answer as for an id that never existed, so the watchlist
        # cannot be used to find out who other people are watching.
        return _page(request, "not_found.html", user, "companies", status_code=404)

    return _page(
        request,
        "company_detail.html",
        user,
        "companies",
        company=company,
        developments=timeline.for_company(db, company),
    )


@router.post("/companies/suggest")
async def suggest_companies(
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Ask for names to propose. They arrive as questions, not competitors."""
    form = await _checked_form(request)
    if form is None:
        return RedirectResponse("/companies?msg=That+form+had+expired.&tone=warning",
                                status_code=303)

    added = discovery.refresh(db, user)
    if not added:
        return RedirectResponse(
            "/companies?msg=Nothing+new+to+suggest.&tone=info", status_code=303
        )
    return RedirectResponse(
        f"/companies?msg={added}+to+look+at.+Nothing+is+watched+until+you+say+so.",
        status_code=303,
    )


@router.post("/companies/{company_id}/confirm")
async def confirm_company(
    company_id: int,
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    form = await _checked_form(request)
    if form is None:
        return RedirectResponse("/companies", status_code=303)

    company = _own_company(db, user, company_id)
    if company is None:
        return RedirectResponse("/companies", status_code=303)

    discovery.decide(db, company, confirmed=True)
    return RedirectResponse(
        f"/companies?msg=Now+watching+{company.name}.&tone=success", status_code=303
    )


@router.post("/companies/{company_id}/dismiss")
async def dismiss_company(
    company_id: int,
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Say no to a suggestion.

    The row is kept rather than deleted, so the name is never proposed again.
    Asking twice is how a feature teaches people to ignore it.
    """
    form = await _checked_form(request)
    if form is None:
        return RedirectResponse("/companies", status_code=303)

    company = _own_company(db, user, company_id)
    if company is None:
        return RedirectResponse("/companies", status_code=303)

    discovery.decide(db, company, confirmed=False)
    return RedirectResponse("/companies?msg=We+will+not+suggest+that+again.",
                            status_code=303)


@router.post("/companies/{company_id}/details")
async def save_company_details(
    company_id: int,
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """What the user knows about a company. Only ever filled in by them."""
    form = await _checked_form(request)
    if form is None:
        return RedirectResponse(f"/companies/{company_id}", status_code=303)

    company = _own_company(db, user, company_id)
    if company is None:
        return RedirectResponse("/companies", status_code=303)

    company.sector = str(form.get("sector", "")).strip()[:120] or None
    company.head_office = str(form.get("head_office", "")).strip()[:120] or None
    company.website = str(form.get("website", "")).strip()[:300] or None
    company.notes = str(form.get("notes", "")).strip()[:4000] or None
    db.commit()
    return RedirectResponse(f"/companies/{company_id}?msg=Saved.&tone=success",
                            status_code=303)


@router.post("/companies")
async def add_company(
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    form = await _checked_form(request)
    if form is None:
        return RedirectResponse("/companies?msg=That+form+had+expired.&tone=warning", status_code=303)

    names = _split(form.get("name"))
    added = _add_companies(db, user, names)
    db.commit()

    if not added:
        return RedirectResponse(
            "/companies?msg=Already+tracking+that.&tone=info", status_code=303
        )
    return RedirectResponse(
        f"/companies?msg=Now+tracking+{added}+more.&tone=success", status_code=303
    )


@router.post("/companies/{company_id}/remove")
async def remove_company(
    company_id: int,
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    form = await _checked_form(request)
    if form is None:
        return RedirectResponse("/companies", status_code=303)

    company = db.get(TrackedCompany, company_id)
    # The ownership check is the point. Without it, anyone could delete
    # anyone's watchlist by guessing an id.
    if company is not None and company.user_id == user.id:
        db.delete(company)
        db.commit()
    return RedirectResponse("/companies?msg=Removed.", status_code=303)


# -- the assistant -----------------------------------------------------------


@router.get("/ask", response_class=HTMLResponse)
def ask_page(
    request: Request,
    user: User = Depends(require_onboarded),
    db: Session = Depends(get_db),
):
    return _page(
        request, "assistant.html", user, "ask",
        answer=None, question=None,
        suggestions=assistant.SUGGESTED_QUESTIONS,
    )


@router.post("/ask", response_class=HTMLResponse)
async def ask(
    request: Request,
    user: User = Depends(require_onboarded),
    db: Session = Depends(get_db),
):
    """Answer one question from this user's own data.

    A POST rather than a GET with a query string, deliberately: the question
    is a business owner describing their own worries, and that does not belong
    in a URL, a browser history or a server log line.
    """
    form = await _checked_form(request)
    if form is None:
        return RedirectResponse("/ask?msg=That+form+had+expired.&tone=warning",
                                status_code=303)

    question = str(form.get("question", ""))
    return _page(
        request, "assistant.html", user, "ask",
        answer=assistant.ask(db, user, question),
        question=question,
        suggestions=assistant.SUGGESTED_QUESTIONS,
    )


# -- the business brief ------------------------------------------------------


@router.post("/profile/brief")
async def generate_brief(
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Ask for a reading of this business. It arrives as a draft to review."""
    form = await _checked_form(request)
    if form is None:
        return RedirectResponse("/settings?msg=That+form+had+expired.&tone=warning",
                                status_code=303)

    row = profiler.refresh(db, user)
    if row is None:
        return RedirectResponse(
            "/settings?msg=We+could+not+produce+a+reading+just+now.&tone=warning#brief",
            status_code=303,
        )
    return RedirectResponse(
        "/settings?msg=Here+is+our+reading.+Correct+anything+that+is+wrong.#brief",
        status_code=303,
    )


@router.post("/profile/brief/accept")
async def accept_brief(
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Take the parts of the brief the user agreed with.

    The only path by which anything the model said about a business reaches
    what that business is sent -- and it runs with exactly the boxes they
    ticked, never with the whole list.
    """
    form = await _checked_form(request)
    if form is None:
        return RedirectResponse("/settings?msg=That+form+had+expired.&tone=warning",
                                status_code=303)

    row = profiler.existing(db, user)
    if row is None:
        return RedirectResponse("/settings", status_code=303)

    profiler.accept(
        db, user, row,
        keywords=request_list(form, "keywords"),
        commodities=request_list(form, "commodities"),
    )
    return RedirectResponse(
        "/settings?msg=Saved.+We+will+use+those+from+now+on.&tone=success#brief",
        status_code=303,
    )


# -- settings ----------------------------------------------------------------


@router.get("/settings", response_class=HTMLResponse)
def settings_page(
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    chosen_topics = {
        row.topic.value
        for row in db.scalars(select(UserTopic).where(UserTopic.user_id == user.id))
    }
    chosen_cities = [
        row.city for row in db.scalars(select(UserCity).where(UserCity.user_id == user.id))
    ]

    return _page(
        request,
        "settings.html",
        user,
        "settings",
        profile=user.profile,
        industries=INDUSTRIES,
        sizes=list(BusinessSize),
        revenues=list(RevenueRange),
        topics=list(Topic),
        cities=COMMON_CITIES,
        chosen_topics=chosen_topics,
        chosen_cities=chosen_cities,
        other_cities=[c for c in chosen_cities if c not in COMMON_CITIES],
        sessions=sessions.active_for(db, user.id),
        this_session=session_id_of(request),
        brief=profiler.existing(db, user),
        groq_ready=bool(get_settings().groq_api_key.get_secret_value()),
    )


@router.post("/settings/interests")
async def save_interests(
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    form = await _checked_form(request)
    if form is None:
        return RedirectResponse("/settings?msg=That+form+had+expired.&tone=warning", status_code=303)

    _replace_topics(db, user, request_list(form, "topics"))
    _replace_cities(db, user, request_list(form, "cities") + _split(form.get("other_cities")))
    db.commit()
    return RedirectResponse("/settings?msg=Saved.&tone=success", status_code=303)


@router.post("/settings/email")
async def save_email_preferences(
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    form = await _checked_form(request)
    if form is None:
        return RedirectResponse("/settings?msg=That+form+had+expired.&tone=warning", status_code=303)

    user.digest_enabled = form.get("digest_enabled") == "on"
    user.immediate_alerts_enabled = form.get("immediate_alerts_enabled") == "on"
    user.digest_hour = _int(form.get("digest_hour"), 8, 0, 23)

    # Turning email back on clears a suppression the user set themselves. It
    # must not clear one caused by a hard bounce: that address is broken, and
    # sending to it again damages our reputation with every mailbox provider.
    if (user.digest_enabled or user.immediate_alerts_enabled) and (
        user.email_suppressed_reason == "unsubscribed"
    ):
        user.email_suppressed_at = None
        user.email_suppressed_reason = None

    db.commit()
    return RedirectResponse("/settings?msg=Email+settings+saved.&tone=success", status_code=303)


@router.post("/settings/profile")
async def save_profile(
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    form = await _checked_form(request)
    if form is None:
        return RedirectResponse("/settings?msg=That+form+had+expired.&tone=warning", status_code=303)

    user.full_name = str(form.get("full_name", "")).strip()[:160] or user.full_name
    user.company_name = str(form.get("company_name", "")).strip()[:200] or None
    user.phone = str(form.get("phone", "")).strip()[:40] or None

    profile = user.profile or BusinessProfile(user_id=user.id)
    industry = str(form.get("industry", "")).strip()
    if industry:
        profile.industry = industry[:80]
    profile.size = _enum(form.get("size"), BusinessSize, profile.size or BusinessSize.SMALL)
    profile.revenue_range = _enum(
        form.get("revenue_range"), RevenueRange, profile.revenue_range or RevenueRange.UNDISCLOSED
    )
    profile.main_products = str(form.get("main_products", "")).strip()[:2000] or None
    profile.main_materials = str(form.get("main_materials", "")).strip()[:2000] or None
    if profile.id is None:
        profile.onboarding_completed_at = dt.datetime.now(dt.UTC)
        db.add(profile)

    db.commit()
    return RedirectResponse("/settings?msg=Saved.&tone=success", status_code=303)


@router.post("/settings/costs")
async def save_cost_profile(
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """The answers the Business Impact Estimator works from.

    Kept as its own form, separate from "your business", because it is the one
    place in the product where filling a field in visibly buys the user
    something: every box answered here turns a "we cannot estimate this" into
    a number. Mixing it into the profile form would hide that.

    Nothing is required and nothing is validated beyond being a number in
    range. A cost mix that adds up to 95 is accepted and the shortfall is
    reported in the estimate's assumptions -- see app/impact/profile.py. A
    form that refuses to save until the percentages total exactly a hundred is
    a form people abandon.
    """
    form = await _checked_form(request)
    if form is None:
        return RedirectResponse("/settings?msg=That+form+had+expired.&tone=warning", status_code=303)

    profile = user.profile or BusinessProfile(user_id=user.id, industry="other")

    profile.pct_raw_materials = _percent(form.get("pct_raw_materials"), profile.pct_raw_materials)
    profile.pct_fuel_transport = _percent(
        form.get("pct_fuel_transport"), profile.pct_fuel_transport
    )
    profile.pct_energy = _percent(form.get("pct_energy"), profile.pct_energy)
    profile.pct_labour = _percent(form.get("pct_labour"), profile.pct_labour)
    profile.pct_other = _percent(form.get("pct_other"), profile.pct_other)
    profile.pct_imported_materials = _percent(
        form.get("pct_imported_materials"), profile.pct_imported_materials
    )
    profile.pct_usd_exposure = _percent(form.get("pct_usd_exposure"), profile.pct_usd_exposure)

    profile.monthly_revenue_pkr = _money(form.get("monthly_revenue_pkr"))
    profile.borrowings_pkr = _money(form.get("borrowings_pkr"))
    profile.has_foreign_debt = form.get("has_foreign_debt") == "on"

    if profile.id is None:
        profile.onboarding_completed_at = dt.datetime.now(dt.UTC)
        db.add(profile)

    db.commit()
    return RedirectResponse(
        "/settings?msg=Saved.+Your+cost+estimates+will+use+this+from+now+on.&tone=success",
        status_code=303,
    )


@router.post("/settings/password")
async def change_password(
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    form = await _checked_form(request)
    if form is None:
        return RedirectResponse("/settings?msg=That+form+had+expired.&tone=warning", status_code=303)

    current = str(form.get("current_password", ""))
    new = str(form.get("new_password", ""))

    if not verify_password(current, user.password_hash):
        return RedirectResponse(
            "/settings?msg=That+is+not+your+current+password.&tone=danger", status_code=303
        )
    if len(new) < MIN_PASSWORD_LENGTH:
        return RedirectResponse(
            f"/settings?msg=At+least+{MIN_PASSWORD_LENGTH}+characters,+please.&tone=warning",
            status_code=303,
        )

    user.password_hash = hash_password(new)
    db.commit()

    # Everywhere except here. If the password was changed because somebody
    # else had it, that somebody must be signed out -- which is the whole
    # reason sessions live in the database.
    signed_out = sessions.destroy_all_for(db, user.id, except_id=session_id_of(request))
    log.info("password changed", extra={"user_id": user.id, "sessions_ended": signed_out})

    return RedirectResponse(
        "/settings?msg=Password+changed.+Other+devices+have+been+signed+out.&tone=success",
        status_code=303,
    )


@router.post("/settings/sessions/end-others")
async def end_other_sessions(
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    form = await _checked_form(request)
    if form is None:
        return RedirectResponse("/settings", status_code=303)

    count = sessions.destroy_all_for(db, user.id, except_id=session_id_of(request))
    return RedirectResponse(
        f"/settings?msg={count}+other+session(s)+ended.&tone=success", status_code=303
    )


# -- helpers -----------------------------------------------------------------


def request_list(form, name: str) -> list[str]:
    """Every value submitted under this name -- a whole checkbox group."""
    return [str(value) for value in form.getlist(name) if str(value).strip()]


def safe_next(url: str | None, fallback: str = "/dashboard") -> str:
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


def _own_company(db: Session, user: User, company_id: int) -> TrackedCompany | None:
    """A company, if it belongs to this user.

    Every competitor route goes through here. Without the ownership check,
    anyone could read or edit anyone's watchlist by guessing an id -- and a
    watchlist is a list of who a business considers a rival, which is not a
    thing to leak.
    """
    company = db.get(TrackedCompany, company_id)
    if company is None or company.user_id != user.id:
        return None
    return company


def _split(value) -> list[str]:
    """Comma or newline separated free text into a clean list."""
    if not value:
        return []
    parts = str(value).replace("\n", ",").split(",")
    return [part.strip() for part in parts if part.strip()]


def _enum(value, enum_cls, default):
    try:
        return enum_cls(str(value))
    except (ValueError, TypeError):
        return default


def _save_identity(profile, form, industry: str) -> None:
    """The business identity and operations answers, from either form.

    Shared by onboarding and settings so the two cannot drift -- a field saved
    on one page and silently dropped on the other is the kind of bug a user
    discovers by losing work.

    Everything except the industry is optional, and an empty box clears the
    field rather than being ignored: a user who deletes their website meant to
    delete it.
    """
    profile.industry = industry[:80]
    profile.business_type = _enum_or_none(form.get("business_type"), BusinessType)
    profile.description = str(form.get("description", "")).strip()[:2000] or None
    profile.primary_city = str(form.get("primary_city", "")).strip()[:120] or None
    profile.website = str(form.get("website", "")).strip()[:300] or None
    profile.registration_no = str(form.get("registration_no", "")).strip()[:80] or None
    profile.year_established = _int_or_none(form.get("year_established"), 1800, 2100)
    profile.employee_count = _int_or_none(form.get("employee_count"), 0, 1_000_000)
    profile.main_products = str(form.get("main_products", "")).strip()[:2000] or None
    profile.main_materials = str(form.get("main_materials", "")).strip()[:2000] or None
    profile.monitoring_keywords = (
        str(form.get("monitoring_keywords", "")).strip()[:1000] or None
    )

    # Only the questions this industry actually asks are read, so a user who
    # switches from logistics to retail does not carry a stale fleet size
    # around in their profile for ever.
    asked = {field for field, _, _ in industry_by_slug(industry).questions}
    answers = {}
    for field in asked:
        value = str(form.get(field, "")).strip()[:500]
        if value:
            answers[field] = value
    profile.operations = answers or None


def _enum_or_none(value, enum_cls):
    if not value:
        return None
    try:
        return enum_cls(str(value))
    except (ValueError, TypeError):
        return None


def _int_or_none(value, low: int, high: int) -> int | None:
    """A bounded integer, or None when the box was left empty.

    Bounded because these reach the database: a year of 20260 is a typo, and
    an employee count of a billion is somebody testing the form.
    """
    text = str(value if value is not None else "").strip()
    if not text:
        return None
    try:
        return max(low, min(high, int(float(text))))
    except ValueError:
        return None


def _percent(value, current=0) -> float:
    """A percentage from a form, clamped to 0-100.

    Clamped rather than rejected because the column has a CHECK constraint on
    it, and a hand-edited form sending 500 should produce a sensible number
    rather than a 500 page. An empty box keeps what was there, so a user who
    fills in half the form does not wipe the other half.
    """
    text = str(value if value is not None else "").strip()
    if not text:
        return float(current or 0)
    try:
        return max(0.0, min(100.0, float(text)))
    except ValueError:
        return float(current or 0)


def _money(value) -> float | None:
    """A rupee figure from a form, or None when it was left blank.

    None is meaningful here and is not the same as zero: "we have not asked
    you what you owe" and "you owe nothing" produce different estimates, and
    the estimator says which one it is looking at.

    Commas and a leading Rs are accepted, because that is how people type
    money, and refusing "1,500,000" would be the form being difficult.
    """
    text = str(value if value is not None else "").strip()
    text = text.replace(",", "").replace("Rs", "").replace("rs", "").strip()
    if not text:
        return None
    try:
        amount = float(text)
    except ValueError:
        return None
    # The column is NUMERIC(18, 2); anything beyond that is a typo, not a
    # business, and would be a database error rather than a form error.
    return max(0.0, min(amount, 9_999_999_999_999.0))


def _int(value, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


def _replace_topics(db: Session, user: User, chosen: list[str]) -> None:
    """Replace, rather than merge. Unticking a box has to mean something."""
    existing = {
        row.topic.value: row
        for row in db.scalars(select(UserTopic).where(UserTopic.user_id == user.id))
    }
    wanted = set()
    for value in chosen:
        try:
            wanted.add(Topic(value))
        except ValueError:
            continue

    for topic in wanted:
        if topic.value not in existing:
            db.add(UserTopic(user_id=user.id, topic=topic))
    for value, row in existing.items():
        if value not in {topic.value for topic in wanted}:
            db.delete(row)


def _replace_cities(db: Session, user: User, chosen: list[str]) -> None:
    existing = {
        row.city.lower(): row
        for row in db.scalars(select(UserCity).where(UserCity.user_id == user.id))
    }
    wanted = {city.strip()[:120] for city in chosen if city.strip()}
    wanted_keys = {city.lower() for city in wanted}

    for city in wanted:
        if city.lower() not in existing:
            db.add(UserCity(user_id=user.id, city=city))
    for key, row in existing.items():
        if key not in wanted_keys:
            db.delete(row)


def _add_companies(db: Session, user: User, names: list[str]) -> int:
    """Add tracked companies, skipping ones already there. Returns how many."""
    existing = {
        row.normalized_name
        for row in db.scalars(
            select(TrackedCompany).where(TrackedCompany.user_id == user.id)
        )
    }
    added = 0
    for name in names:
        normalised = normalize_company(name)
        if not normalised or normalised in existing:
            continue
        existing.add(normalised)
        db.add(
            TrackedCompany(
                user_id=user.id,
                name=name.strip()[:200],
                normalized_name=normalised[:200],
                # Somebody typed it, which is what confirmed means. Only a
                # name the model proposed starts life as a question.
                status=WatchStatus.CONFIRMED,
            )
        )
        added += 1
    return added

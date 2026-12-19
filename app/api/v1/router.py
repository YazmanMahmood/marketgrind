"""The JSON routes.

Each one gathers, serialises and returns. The judgements -- what is relevant,
what something costs, why an article reached somebody -- were made by code
that already existed and is already tested, and none of them is repeated here
or on the TypeScript side.

**Authentication** is the same signed cookie the Jinja pages use, so a user
signed in at `/` is signed in here. Unauthenticated requests get 401 with a
JSON body rather than the 303 redirect the HTML pages return: a redirect to a
login page is the correct answer for a browser following a link and the wrong
one for `fetch`, which would follow it and hand the caller a page of HTML.

The three `/auth` routes are where a session now *starts*, as well as where it
is checked. They were added when sign-in and registration became Next pages:
the cookie, the signature and the `sessions` row are all unchanged, and only
the shape of the request that asks for one is different. The admin portal
still posts forms to its own login and is unaffected.

**Mutating routes require `X-CSRF-Token`** matching the session, which
`GET /api/v1/me` returns. Same mechanism as the forms, so there is one thing
to reason about. A custom header is also unforgeable cross-origin, which
`SameSite=Lax` already makes unnecessary but costs nothing to add.

**Tenant isolation** is per query. Every route takes the authenticated user
and every query filters on their id.
"""

from __future__ import annotations

import datetime as dt
import secrets
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import countries, geo
from app.api.v1 import schemas, serialise
# Re-exported on purpose: every route below depends on these, and they
# live in their own module so app/api/v1/settings.py can use them too.
from app import ratelimit
from app.api.v1.deps import require_person, client_ip, require_api_user, require_csrf, require_llm_budget
from app.db import get_db
from app.logging import get_logger
from app.models.user import User
from app.web.deps import (
    csrf_token_for,
    current_user,
    end_session,
    safe_next,
    start_session,
)
from app.web.security import MIN_PASSWORD_LENGTH, hash_password, verify_password

router = APIRouter(prefix="/api/v1", tags=["api"])
log = get_logger("api")


# -- identity ----------------------------------------------------------------


@router.get("/me", response_model=schemas.MeOut)
def me(request: Request, person: User = Depends(require_person), db: Session = Depends(get_db)):
    """Who is asking, their business, and the CSRF token for changing things.

    The person's own name and address; the business of their team owner when
    they are a member, so every page formats and filters for that business.
    """
    from app.users.teams import business_of

    out = serialise.me(person, csrf_token_for(request))
    business = business_of(person)
    if business is not person:
        out.business = serialise.business(business)
        out.company_name = business.company_name
    has_members = db.scalar(select(User.id).where(User.business_owner_id == person.id).limit(1))
    out.team_role = person.team_role or ("owner" if has_members else None)
    return out


# -- authentication ----------------------------------------------------------
#
# These three are the only routes here that a stranger may call, and the only
# ones that set or clear the session cookie. They exist because the sign-in
# and registration pages are now Next pages: a form that posted to Jinja got
# an HTML page back and a redirect, neither of which `fetch` can act on.
#
# The cookie itself is unchanged -- same name, same signature, same session
# row. Nothing about how this application decides who is signed in moved; only
# the shape of the request that starts a session did. That is what keeps the
# admin portal, which still posts forms, working beside this.


@lru_cache(maxsize=1)
def _unmatchable_hash() -> str:
    """A stored hash for an account that does not exist.

    Built from random bytes, so no password verifies against it, and cached
    because deriving it is as expensive as any other scrypt call -- which is
    the point, but only needs paying once per process.
    """
    return hash_password(secrets.token_urlsafe(32))


def _after_signing_in(user: User, wanted: str | None) -> str:
    """Where this person should land.

    Decided here rather than in the browser for two reasons. Only the server
    knows whether the account finished onboarding, and a dashboard with no
    business profile behind it is an empty page the reader cannot fix from.
    And where a redirect may point is a security question: `safe_next` is
    what stops `?next=//evil.example` turning our login into somebody's
    phishing page.
    """
    profile = user.profile
    if profile is None or profile.onboarding_completed_at is None:
        return "/onboarding"
    return safe_next(wanted, fallback="/overview")


@router.post("/auth/login", response_model=schemas.SessionOut)
def sign_in(
    body: schemas.SignInIn,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Start a session.

    No CSRF token is required and none could be: there is no session yet to
    hold one. `SameSite=Lax` is what stands in for it, and the consequence of
    a forged sign-in -- somebody being logged into an account the attacker
    already has the password for -- is not worth a token exchange to prevent.

    A wrong email and a wrong password give the same answer, and so does a
    deactivated account. Distinguishing them would confirm which addresses
    have accounts here, which is the one thing a stranger learns for free
    otherwise -- and that includes answering in a different amount of time,
    which is why the hash runs even when there is nobody to check it against.
    """
    email = body.email.strip().lower()
    # Counted before the hash runs: a locked-out address costs the attacker
    # a round trip and costs us nothing. Both counters answer the same way,
    # and neither says which one tripped.
    ip = client_ip(request)
    if not ratelimit.SIGN_IN_BY_IP.allow(f"ip:{ip}") or not ratelimit.SIGN_IN_ATTEMPTS.allow(
        f"ip:{ip}:{email}"
    ):
        log.warning("sign-in throttled", extra={"email_domain": email.rpartition("@")[2]})
        raise HTTPException(
            status_code=429, detail="Too many attempts. Wait a few minutes and try again."
        )

    user = db.scalars(select(User).where(User.email == email)).first()

    if user is None or not user.is_active:
        # Hash anyway, against a password nobody has. scrypt is deliberately
        # slow, so returning here without it would answer an address with no
        # account behind it in a fraction of the time a wrong password takes.
        # That gap is measurable from outside and hands back exactly the
        # enumeration the identical message is meant to deny.
        verify_password(body.password, _unmatchable_hash())
        ok = False
    else:
        ok = verify_password(body.password, user.password_hash)

    if not ok or user is None:
        # The domain, not the address: enough to spot someone working through
        # one company's staff, without writing a stranger's email to a log.
        log.info("sign-in refused", extra={"email_domain": email.rpartition("@")[2]})
        raise HTTPException(status_code=401, detail="Those details were not accepted.")

    ratelimit.SIGN_IN_ATTEMPTS.clear(f"ip:{ip}:{email}")
    csrf = start_session(request, response, db, user)
    return schemas.SessionOut(csrf_token=csrf, next=_after_signing_in(user, body.next))


@router.post("/auth/register", response_model=schemas.SessionOut, status_code=201)
def register(
    body: schemas.RegisterIn,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Create an account and sign into it.

    Errors come back per field rather than as one sentence, because a form
    that says "something was wrong" makes the reader hunt for it. The shape
    is `{"message": ..., "fields": {...}}` under `detail`, which the
    TypeScript client unpacks onto the inputs.

    Signing in straight away is deliberate: an account nobody is logged into
    is an account that has to be logged into, and the next thing we ask for
    is onboarding, which needs a session anyway.
    """
    # Empty rather than absent: the column is NOT NULL, and the email
    # templates already guard on `full_name` and greet without a name when
    # there is not one. Onboarding fills it in on the very next screen.
    full_name = (body.full_name or "").strip()
    email = body.email.strip().lower()
    company_name = (body.company_name or "").strip()
    phone = (body.phone or "").strip()

    if not ratelimit.REGISTRATIONS_BY_IP.allow(f"ip:{client_ip(request)}"):
        raise HTTPException(
            status_code=429,
            detail={"message": "Too many new accounts from here. Try again in an hour.", "fields": {}},
        )

    errors: dict[str, str] = {}
    if "@" not in email or "." not in email.rsplit("@", 1)[-1]:
        errors["email"] = "That does not look like an email address."
    if len(body.password) < MIN_PASSWORD_LENGTH:
        errors["password"] = f"At least {MIN_PASSWORD_LENGTH} characters, please."

    if not errors and db.scalars(select(User).where(User.email == email)).first():
        # Said plainly. Hiding it would be security theatre: the sign-in page
        # reveals the same thing to anyone who tries a password, and the cost
        # is a person who cannot work out why registration silently failed.
        errors["email"] = "There is already an account with this address. Sign in instead."

    if errors:
        raise HTTPException(
            status_code=422,
            detail={"message": "That form needs another look.", "fields": errors},
        )

    user = User(
        email=email,
        full_name=full_name,
        company_name=company_name or None,
        phone=phone or None,
        password_hash=hash_password(body.password),
    )
    db.add(user)
    db.commit()

    csrf = start_session(request, response, db, user)
    log.info("account created", extra={"user_id": user.id})
    # Always onboarding: a brand new account has no profile by definition.
    return schemas.SessionOut(csrf_token=csrf, next="/onboarding")


@router.post(
    "/auth/logout",
    response_model=schemas.OkOut,
    dependencies=[Depends(require_csrf)],
)
def sign_out(request: Request, response: Response, db: Session = Depends(get_db)):
    """End this session, and delete the row behind it.

    CSRF-protected, unlike sign-in, because here there *is* a session to
    forge against. Being signed out by a hostile page is a small harm, but it
    is a real one and the token is already in hand.

    Idempotent: signing out of a session that has already gone is a 200, not
    an error, because the caller wanted to be signed out and they are.
    """
    end_session(request, response, db)
    return schemas.OkOut(message="Signed out.")


# -- the catalogue -----------------------------------------------------------


@router.get("/industries", response_model=list[schemas.IndustryOut])
def industries(_user: User = Depends(require_api_user)):
    """Every industry, with what a business in it buys.

    Behind the sign-in like everything else, though there is nothing private
    in it. The alternative was a second copy of the table in TypeScript, and
    `web/lib/markets.ts` is already carrying one of those -- guarded by a
    test that parses it, which is the price of the duplication. One copy
    served over the wire costs a request and cannot drift at all.
    """
    from app.business.industries import INDUSTRIES as INDUSTRY_TABLE

    return [
        schemas.IndustryOut(
            value=industry.slug,
            label=industry.label,
            commodities=list(industry.commodities),
        )
        for industry in INDUSTRY_TABLE
    ]


@router.get("/geo")
def geo_lists(_user: User = Depends(require_api_user)) -> dict:
    """Markets, their cities and the areas inside each, plus the pick-lists
    the onboarding form offers instead of boxes to type in. One copy, served
    (see app/geo.py); the browser never holds a second one."""
    from app import geo

    return geo.payload()


# -- overview ----------------------------------------------------------------


@router.get("/overview", response_model=schemas.OverviewOut)
def overview(user: User = Depends(require_api_user), db: Session = Depends(get_db)):
    from app.users import overview as overview_module

    from app.users import visits

    currency = user.profile.currency if user.profile else countries.DEFAULT_CURRENCY
    return serialise.overview(
        overview_module.build(db, user), currency, since=visits.since(user)
    )


# -- business impact ---------------------------------------------------------


@router.get("/impact", response_model=schemas.ImpactLedgerOut)
def impact(
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
    days: int = Query(90, ge=7, le=365),
):
    """What the last quarter did to this business's costs.

    Reads only. Every figure here was computed when its article was analysed
    and written to `impact_estimates` with its full working; this adds them
    up and calls nothing. A page that re-ran the estimator on load would be
    slow, non-deterministic, and would quietly re-price old news against a
    profile that has since changed.

    One entry per real change rather than per article -- three outlets on one
    OGRA revision are one fuel rise -- using the same deduplication the
    dashboard's exposure tile obeys, so the two can never disagree.
    """
    import datetime as dt

    from app.impact import ledger as impact_ledger

    data = impact_ledger.build(db, user, window=dt.timedelta(days=days))
    return serialise.impact_ledger(data)


@router.get("/impact/{article_id}/working", response_model=schemas.ImpactWorkingOut)
def impact_working(
    article_id: int,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """Where one figure came from: the facts, the dials and the profile.

    All three are snapshots stored with the estimate, not fresh lookups. A
    figure explained by today's coefficients would not be an explanation of
    that figure, and the columns exist precisely so the answer survives a
    retune and a profile edit.

    404 when this user has no estimate for the article -- including when the
    article exists and belongs to somebody else's feed. An estimate is
    computed against one business's profile and is nobody else's business.
    """
    from app.impact import ledger as impact_ledger
    from app.models.content import Article

    estimate = impact_ledger.working(db, user, article_id)
    if estimate is None:
        raise HTTPException(status_code=404, detail="No estimate for that article.")

    article = db.get(Article, article_id)
    return serialise.impact_working(estimate, article)


# -- the intelligence feed ---------------------------------------------------


@router.get("/feed", response_model=schemas.FeedOut)
def feed(
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
    topic: str | None = None,
    urgency: str | None = None,
    unread: bool = False,
    saved: bool = False,
    q: str | None = None,
    offset: int = Query(0, ge=0, le=100_000),
    limit: int = Query(25, ge=1, le=100),
):
    from app.users import feed as feed_module
    from app.users import visits

    items, total = feed_module.browse(
        db, user, topic=topic, urgency=urgency, unread_only=unread,
        bookmarked_only=saved, search=q, offset=offset, limit=limit,
    )
    return schemas.FeedOut(
        items=[
            serialise.event(item.article, item.match, since=visits.since(user))
            for item in items
        ],
        total=total,
        offset=offset,
        limit=limit,
    )


def _watch_out(db: Session, watch) -> schemas.PriceWatchOut:
    from app.models.content import ExtractedFact

    article_id = None
    if watch.triggered_fact_id:
        fact = db.get(ExtractedFact, watch.triggered_fact_id)
        article_id = fact.article_id if fact else None
    return schemas.PriceWatchOut(
        id=watch.id, commodity=watch.commodity, unit=watch.unit, direction=watch.direction,
        threshold=float(watch.threshold), active=watch.active, created_at=watch.created_at,
        triggered_at=watch.triggered_at,
        triggered_value=float(watch.triggered_value) if watch.triggered_value is not None else None,
        triggered_article_id=article_id,
    )


def _own_watch(db: Session, user: User, watch_id: int):
    from app.models.workspace import PriceWatch

    watch = db.get(PriceWatch, watch_id)
    if watch is None or watch.user_id != user.id:
        raise HTTPException(status_code=404, detail="No such price watch.")
    return watch


@router.get("/price-watches", response_model=list[schemas.PriceWatchOut])
def list_price_watches(user: User = Depends(require_api_user), db: Session = Depends(get_db)):
    """The reader's price watches, newest first."""
    from app.users import price_watches

    return [_watch_out(db, watch) for watch in price_watches.for_user(db, user)]


@router.post("/price-watches", response_model=schemas.PriceWatchOut, dependencies=[Depends(require_csrf)])
def add_price_watch(
    body: schemas.PriceWatchIn,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """Watch a price. Fires on the first verified figure printed from now on
    that is on the far side of the threshold, in the same unit."""
    from app.users import price_watches

    try:
        watch = price_watches.create(db, user, body.commodity, body.direction, body.threshold, body.unit)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _watch_out(db, watch)


@router.post("/price-watches/{watch_id}/rearm", response_model=schemas.PriceWatchOut, dependencies=[Depends(require_csrf)])
def rearm_price_watch(watch_id: int, user: User = Depends(require_api_user), db: Session = Depends(get_db)):
    """Watch again from now, after it fired."""
    from app.users import price_watches

    watch = _own_watch(db, user, watch_id)
    price_watches.rearm(db, watch)
    return _watch_out(db, watch)


@router.post("/price-watches/{watch_id}/delete", response_model=schemas.OkOut, dependencies=[Depends(require_csrf)])
def delete_price_watch(watch_id: int, user: User = Depends(require_api_user), db: Session = Depends(get_db)):
    """Stop watching. The reader's own row; removing it loses nothing else."""
    watch = _own_watch(db, user, watch_id)
    db.delete(watch)
    db.commit()
    return schemas.OkOut(message="Price watch removed.")


def _brief_out(brief, shared_until=None) -> schemas.WeeklyBriefOut:
    return schemas.WeeklyBriefOut(
        business=brief.business,
        week_ending=brief.week_ending,
        currency=brief.currency,
        items=[schemas.WeeklyBriefItemOut(**vars(item)) for item in brief.items],
        exposure_low=brief.exposure_low,
        exposure_high=brief.exposure_high,
        priced=brief.priced,
        can_price=brief.can_price,
        total_items=brief.total_items,
        urgent_count=brief.urgent_count,
        upcoming=[
            schemas.CalendarEventOut(
                country=event.country, kind=event.kind, kind_label=event.kind_label,
                title=event.title, date=event.date, source_name=event.source_name,
                source_url=event.source_url, verified_on=event.verified_on, note=event.note or None,
            )
            for event in brief.upcoming
        ],
        shared_until=shared_until,
    )


@router.get("/brief/weekly", response_model=schemas.WeeklyBriefOut)
def weekly_brief(user: User = Depends(require_api_user), db: Session = Depends(get_db)):
    """This week's brief for the reader. Gathered, not written: every part is
    the same arithmetic Today and the calendar already show."""
    from app.users import weekly_brief as brief_module

    out = _brief_out(brief_module.build(db, user))
    out.link_live_until = brief_module.shared_until(user)
    return out


@router.post("/brief/weekly/share", response_model=schemas.ShareLinkOut, dependencies=[Depends(require_csrf)])
def share_weekly_brief(user: User = Depends(require_api_user), db: Session = Depends(get_db)):
    """A link to this brief that anyone can open for seven days. It shows the
    brief as it stands when opened, and stops working on its own."""
    import datetime as dt

    from app.users import weekly_brief as brief_module

    token = brief_module.share_token(user)
    db.commit()
    return schemas.ShareLinkOut(
        path=f"/brief/{token}",
        expires_at=dt.datetime.now(dt.UTC) + dt.timedelta(seconds=brief_module.SHARE_MAX_AGE_SECONDS),
    )


@router.get("/brief/shared/{token}", response_model=schemas.WeeklyBriefOut)
def shared_weekly_brief(token: str, db: Session = Depends(get_db)):
    """A shared brief, without a sign-in. 410 once the link has expired or if
    it was never valid -- the same answer for both, as for every signed link."""
    from app.users import weekly_brief as brief_module

    user = brief_module.shared_user(db, token)
    if user is None:
        raise HTTPException(status_code=410, detail="This link has expired or was withdrawn.")
    return _brief_out(brief_module.build(db, user))


@router.post("/brief/weekly/share/stop", response_model=schemas.OkOut, dependencies=[Depends(require_csrf)])
def stop_sharing_weekly_brief(
    request: Request, user: User = Depends(require_api_user), db: Session = Depends(get_db)
):
    """Withdraw every link to this business's brief at once."""
    from app.api.v1.deps import person_of
    from app.users import weekly_brief as brief_module
    from app.users.teams import record as _audit

    brief_module.stop_sharing(user)
    _audit(db, user, person_of(request, user), "stopped sharing the weekly brief", commit=False)
    db.commit()
    return schemas.OkOut(message="Every link to this brief has stopped working.")


# -- telegram ------------------------------------------------------------------


def _telegram_out(person: User, code: str | None = None) -> schemas.TelegramOut:
    from app.alerts import telegram

    return schemas.TelegramOut(
        available=telegram.configured(),
        connected=bool(person.telegram_chat_id),
        bot_link=telegram.bot_link(),
        code=code,
        code_expires_at=person.telegram_link_expires_at if code else None,
    )


@router.get("/telegram", response_model=schemas.TelegramOut)
def telegram_status(person: User = Depends(require_person)):
    """The person's own channel, so a team member connects their own phone."""
    return _telegram_out(person)


@router.post("/telegram/connect", response_model=schemas.TelegramOut, dependencies=[Depends(require_csrf)])
def telegram_connect(person: User = Depends(require_person), db: Session = Depends(get_db)):
    """A one-time code to send the bot. Refused when the channel is off here."""
    from app.alerts import telegram

    if not telegram.configured():
        raise HTTPException(status_code=409, detail="Telegram is not available on this installation.")
    return _telegram_out(person, telegram.start_link(db, person))


@router.post("/telegram/disconnect", response_model=schemas.TelegramOut, dependencies=[Depends(require_csrf)])
def telegram_disconnect(person: User = Depends(require_person), db: Session = Depends(get_db)):
    from app.alerts import telegram

    telegram.disconnect(db, person)
    return _telegram_out(person)


# -- browser notifications ---------------------------------------------------


def _push_out(db: Session, person: User) -> schemas.PushOut:
    from app.alerts import webpush

    available = webpush.configured()
    return schemas.PushOut(
        available=available,
        public_key=webpush.public_key(),
        browsers=len(webpush.subscriptions(db, person)) if available else 0,
    )


@router.get("/push", response_model=schemas.PushOut)
def push_status(person: User = Depends(require_person), db: Session = Depends(get_db)):
    """The person's own browsers: a team member allows their own."""
    return _push_out(db, person)


@router.post("/push/subscribe", response_model=schemas.PushOut, dependencies=[Depends(require_csrf)])
def push_subscribe(
    body: schemas.PushSubscriptionIn, person: User = Depends(require_person), db: Session = Depends(get_db)
):
    from app.alerts import webpush

    if not webpush.configured():
        raise HTTPException(status_code=409, detail="Notifications are not available on this installation.")
    try:
        webpush.subscribe(db, person, body.endpoint, body.p256dh, body.auth)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _push_out(db, person)


@router.post("/push/unsubscribe", response_model=schemas.PushOut, dependencies=[Depends(require_csrf)])
def push_unsubscribe(
    body: schemas.PushSubscriptionIn, person: User = Depends(require_person), db: Session = Depends(get_db)
):
    from app.alerts import webpush

    webpush.unsubscribe(db, person, body.endpoint)
    return _push_out(db, person)


# -- teams ---------------------------------------------------------------------


def _team_out(db: Session, business: User, person: User) -> schemas.TeamOut:
    from app.users import teams

    owner_view = person.id == business.id
    return schemas.TeamOut(
        owner_email=business.email,
        you_are="owner" if owner_view else "member",
        members=[
            schemas.TeamMemberOut(id=row.id, email=row.email, name=row.full_name or None)
            for row in teams.members_of(db, business)
        ],
        invites=[
            schemas.TeamInviteOut(id=row.id, email=row.email, expires_at=row.expires_at)
            for row in (teams.pending(db, business) if owner_view else [])
        ],
        audit=[
            schemas.AuditEntryOut(
                at=row.created_at, who=row.actor_email, action=row.action, detail=row.detail or {}
            )
            for row in teams.audit_log(db, business, limit=50)
        ],
    )


@router.get("/team", response_model=schemas.TeamOut)
def team(request: Request, user: User = Depends(require_api_user), db: Session = Depends(get_db)):
    """The people who read this business, pending invitations (owner only),
    and the audit log of changes to the business."""
    from app.api.v1.deps import person_of

    return _team_out(db, user, person_of(request, user))


@router.post("/team/invites", response_model=schemas.TeamInviteCreatedOut, dependencies=[Depends(require_csrf)])
def invite_member(
    body: schemas.TeamInviteIn,
    request: Request,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """Invite a colleague by address. Returns a link the owner sends themselves;
    nothing is emailed from here. It works once, for that address, for seven days."""
    from app.api.v1.deps import person_of
    from app.users import teams

    if person_of(request, user).id != user.id:
        raise HTTPException(status_code=403, detail="Only the owner can invite.")
    try:
        row, token = teams.invite(db, user, body.email)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return schemas.TeamInviteCreatedOut(id=row.id, email=row.email, expires_at=row.expires_at, path=f"/join/{token}")


@router.post("/team/join/{token}", response_model=schemas.OkOut, dependencies=[Depends(require_csrf)])
def join_team(token: str, person: User = Depends(require_person), db: Session = Depends(get_db)):
    """Accept an invitation: from now on this account reads the owner's business."""
    from app.users import teams

    try:
        owner = teams.accept(db, person, token)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return schemas.OkOut(message=f"You are now on {owner.company_name or owner.email}'s team.")


@router.post("/team/members/{member_id}/remove", response_model=schemas.OkOut, dependencies=[Depends(require_csrf)])
def remove_member(
    member_id: int, request: Request, user: User = Depends(require_api_user), db: Session = Depends(get_db)
):
    from app.api.v1.deps import person_of
    from app.users import teams

    if person_of(request, user).id != user.id:
        raise HTTPException(status_code=403, detail="Only the owner can remove a member.")
    try:
        member = teams.remove(db, user, member_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return schemas.OkOut(message=f"{member.email} no longer reads this business.")


@router.post("/team/leave", response_model=schemas.OkOut, dependencies=[Depends(require_csrf)])
def leave_team(person: User = Depends(require_person), db: Session = Depends(get_db)):
    from app.users import teams

    try:
        teams.leave(db, person)
    except LookupError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return schemas.OkOut(message="You have left the team.")


@router.get("/what-if", response_model=schemas.WhatIfOut)
def what_if(
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
    scenario: str | None = Query(default=None, max_length=40),
    change: float | None = Query(default=None, ge=-1000, le=1000),
    commodity: str | None = Query(default=None, max_length=80),
):
    """"If diesel rises 10%, what does it cost me?" -- worked by the formula that
    prices real articles, on the reader's own profile. Without a scenario,
    only the choices. Reads; stores nothing."""
    from app.business.industries import dependencies_for
    from app.impact import what_if as what_if_module

    profile = user.profile
    choices = [
        schemas.WhatIfScenarioOut(key=item.key, label=item.label, unit=item.unit)
        for item in what_if_module.scenarios_for(profile.country if profile else None)
    ]
    bought = sorted(dependencies_for(profile).commodities)[:40] if profile else []
    impact = None
    if scenario and change is not None:
        outcome = what_if_module.run(db, profile, scenario, change, commodity)
        impact = schemas.ImpactOut(
            estimated=outcome.estimated,
            unestimable_reason=outcome.unestimable_reason,
            pct_low=outcome.pct_of_cost.low if outcome.pct_of_cost else None,
            pct_high=outcome.pct_of_cost.high if outcome.pct_of_cost else None,
            amount_low=outcome.money.low if outcome.money else None,
            amount_high=outcome.money.high if outcome.money else None,
            currency=(profile.currency if profile else None) or countries.DEFAULT_CURRENCY,
            confidence=outcome.confidence.value if outcome.confidence else None,
            time_horizon=outcome.time_horizon,
            effect_channel=outcome.effect_channel,
            explanation=outcome.explanation or None,
            assumptions=list(outcome.assumptions),
            actions=list(outcome.actions),
        )
    return schemas.WhatIfOut(scenarios=choices, commodities=bought, impact=impact)


@router.get("/tenders", response_model=schemas.TendersOut)
def tenders_list(user: User = Depends(require_api_user), db: Session = Depends(get_db)):
    """Open tenders from official registers that match this business, soonest
    closing first, and for each market whether a register is covered."""
    from app import tenders
    from app.models.workspace import TenderMatch

    watched = {
        row.tender_id: row
        for row in db.scalars(select(TenderMatch).where(TenderMatch.user_id == user.id))
    }
    markets = list(user.profile.market_codes if user.profile else (countries.DEFAULT_COUNTRY,))
    return schemas.TendersOut(
        items=[
            schemas.TenderOut(
                id=tender.id, country=tender.source.country if tender.source else "", source=tenders.SOURCE_NAME,
                title=tender.title, buyer=tender.organisation, category=tender.sector, url=tender.url,
                closes_at=tender.closing_at, days_left=tenders.days_left(user, tender.closing_at), matched_term=term,
                watching=bool(watched.get(tender.id) and watched[tender.id].watching),
                value_amount=float(tender.estimated_value) if tender.estimated_value is not None else None,
                value_currency=tender.currency if tender.estimated_value is not None else None,
            )
            for tender, term in tenders.matches_for(db, user)
        ],
        coverage=[
            schemas.RegulationCoverageOut(
                country=code,
                source=(tenders.COVERAGE.get(code) or {}).get("source"),
                note=(tenders.COVERAGE.get(code) or {}).get("note")
                or (None if code in tenders.COVERAGE else "No official tender register verified for this market yet."),
            )
            for code in markets
        ],
        terms=tenders.terms_for(user),
    )


@router.post("/tenders/{tender_id}/remind", response_model=schemas.OkOut, dependencies=[Depends(require_csrf)])
def tender_remind(tender_id: int, user: User = Depends(require_api_user), db: Session = Depends(get_db)):
    """Turn reminders on or off for one matched tender."""
    from app import tenders
    from app.models.workspace import TenderMatch

    found = {tender.id: term for tender, term in tenders.matches_for(db, user)}
    if tender_id not in found:
        raise HTTPException(status_code=404, detail="No such open tender for your business.")
    row = db.scalar(select(TenderMatch).where(TenderMatch.user_id == user.id, TenderMatch.tender_id == tender_id))
    if row is None:
        row = TenderMatch(user_id=user.id, tender_id=tender_id, matched_term=found[tender_id])
        db.add(row)
    row.watching = not row.watching
    db.commit()
    return schemas.OkOut(
        message="We will remind you 7 and 2 days before it closes." if row.watching else "Reminders off."
    )


@router.get("/regulations", response_model=schemas.RegulationsOut)
def regulations_list(
    upcoming: bool = Query(False),
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """Official regulations in the reader's markets, with the dates their
    publishers state, and for each market whether a verified source exists."""
    from app import regulations

    markets = list(user.profile.market_codes if user.profile else (countries.DEFAULT_COUNTRY,))
    rows = regulations.for_markets(db, markets, upcoming_only=upcoming)
    return schemas.RegulationsOut(
        items=[
            schemas.RegulationOut(
                id=row.id, country=row.country, source=row.source, number=row.number, title=row.title,
                summary=row.summary, url=row.url, issued_on=row.issued_on, effective_on=row.effective_on,
                sectors=list(row.sectors or []),
            )
            for row in rows
        ],
        coverage=[
            schemas.RegulationCoverageOut(
                country=code,
                source=(regulations.COVERAGE.get(code) or {}).get("source"),
                licence=(regulations.COVERAGE.get(code) or {}).get("licence"),
                note=(regulations.COVERAGE.get(code) or {}).get("note")
                or (None if code in regulations.COVERAGE else "No verified official source for this market yet."),
            )
            for code in markets
        ],
    )


@router.get("/calendar", response_model=schemas.CalendarOut)
def calendar(
    user: User = Depends(require_api_user),
    days: int = Query(14, ge=1, le=180),
    db: Session = Depends(get_db),
):
    """Scheduled events in the reader's markets, from official calendars only.

    Read from config/calendar.yaml, where each event carries the official
    URL it was read from; regulations with a future effective date are
    added by the regulation tracker. Nothing is predicted.
    """
    from app import watch_next

    markets = user.profile.market_codes if user.profile else (countries.DEFAULT_COUNTRY,)
    items = watch_next.upcoming(markets, days=days)
    try:
        from app import regulations

        items = sorted(
            [*items, *regulations.upcoming_for(db, user, days=days)],
            key=lambda event: (event.date, event.country, event.title),
        )
    except ImportError:
        pass
    held = watch_next.markets_with_calendar()
    return schemas.CalendarOut(
        days=days,
        items=[
            schemas.CalendarEventOut(
                country=event.country,
                kind=event.kind,
                kind_label=event.kind_label,
                title=event.title,
                date=event.date,
                source_name=event.source_name,
                source_url=event.source_url,
                verified_on=event.verified_on,
                note=event.note or None,
            )
            for event in items
        ],
        markets_without_calendar=[code for code in markets if code not in held],
    )


@router.post("/visits", response_model=schemas.VisitOut, dependencies=[Depends(require_csrf)])
def record_visit(user: User = Depends(require_person), db: Session = Depends(get_db)):
    """The reader is here. Moves the end of their visit forward, and starts
    a new one after half an hour away. Answers with the "new since" line."""
    from app.users import visits

    return schemas.VisitOut(since=visits.record(db, user))


@router.get("/search", response_model=schemas.SearchOut)
def search(
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
    q: str = Query(..., min_length=1, max_length=120),
    limit: int = Query(6, ge=1, le=20),
):
    """What the command palette offers for a few typed letters.

    The reader's own things only: companies they watch, prices on their
    dependency list, and items in their own feed. Read-only and additive;
    every result is something a page already shows them, reached by the
    same queries those pages use.
    """
    from sqlalchemy import func

    from app.business import dependencies as deps
    from app.models.user import TrackedCompany
    from app.users import feed as feed_module

    term = q.strip()
    needle = term.lower()

    companies = db.scalars(
        select(TrackedCompany)
        .where(
            TrackedCompany.user_id == user.id,
            func.lower(TrackedCompany.name).contains(needle),
        )
        .order_by(TrackedCompany.name)
        .limit(limit)
    ).all()
    prices = [
        row for row in deps.ensure(db, user)
        if needle in (row.label or "").lower() or needle in (row.slug or "").lower()
    ][:limit]
    items, _total = feed_module.browse(db, user, search=term, limit=limit)

    return schemas.SearchOut(
        q=term,
        companies=[
            schemas.SearchHitOut(
                kind="company", label=row.name, href=f"/competitors/{row.id}",
                detail=row.status.value if row.status else None,
            )
            for row in companies
        ],
        prices=[
            schemas.SearchHitOut(
                kind="price", label=row.label, href=f"/costs/prices?commodity={row.slug}",
                detail=row.unit or None,
            )
            for row in prices
        ],
        items=[
            schemas.SearchHitOut(
                kind="item", label=item.article.display_title, href=f"/feed/{item.article.id}",
                detail=item.article.source.name if item.article.source else None,
            )
            for item in items
        ],
    )


@router.get("/facts", response_model=schemas.FactsOut)
def facts(
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
    commodity: str | None = Query(default=None, max_length=80),
    days: int = Query(default=None, description="How far back to read."),
    offset: int = Query(0, ge=0, le=100_000),
    limit: int = Query(50, ge=1, le=200),
):
    """Every figure our sources printed, with the sentence it came from.

    Not per reader: the same ledger for everyone, which is what makes it
    checkable. The per-commodity summaries are arithmetic over stored rows
    and carry their readings so a client can draw them without a second
    request.
    """
    from app.users import facts as facts_module

    from app.business.dependencies import markets_of

    window = facts_module.window_for(days)
    rows, total = facts_module.browse(
        db, commodity=commodity or None, days=window, offset=offset, limit=limit,
        markets=markets_of(user),
    )
    return schemas.FactsOut(
        items=[serialise.fact_row(fact, article) for fact, article in rows],
        total=total,
        offset=offset,
        limit=limit,
        commodity=commodity or None,
        window_days=window,
        window_choices=list(facts_module.WINDOW_CHOICES),
        commodities=[
            serialise.fact_commodity(summary)
            for summary in facts_module.summaries(db, days=window, markets=markets_of(user))
        ],
    )


@router.get("/analysis/competitive", response_model=schemas.CompetitiveAnalysisOut)
def competitive_analysis(
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
    days: int = Query(default=None, description="How far back to read."),
):
    """The watchlist as a whole, and the brief if one has been written.

    A GET calls no model: it serves the matrix and the numbered evidence,
    and the brief only from the cache. Writing one is the POST below.
    """
    from app.competitors import analysis

    data = analysis.analyse(db, user, days=analysis.window_for(days), write=False)
    return serialise.competitive_analysis(data, analysis.WINDOW_CHOICES)


@router.post(
    "/analysis/competitive",
    response_model=schemas.CompetitiveAnalysisOut,
    dependencies=[Depends(require_csrf)],
)
def write_competitive_analysis(
    body: schemas.CompetitiveAnalysisIn,
    user: User = Depends(require_llm_budget),
    db: Session = Depends(get_db),
):
    """Write the brief. A POST because it spends money; cached a fortnight
    per reader, window and set of evidence, so asking twice is free."""
    from app.competitors import analysis

    data = analysis.analyse(db, user, days=analysis.window_for(body.days), write=True)
    return serialise.competitive_analysis(data, analysis.WINDOW_CHOICES)


@router.get("/alerts", response_model=schemas.AlertsOut)
def alerts(
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
    limit: int = Query(50, ge=1, le=200),
):
    """What has been sent to this reader, newest first.

    A record, not a feed: the rows the sender wrote when it sent, with the
    articles each carried, so "did my digest go?" has an answer on screen.
    """
    from app.models.content import Article
    from app.models.matching import Notification, NotificationItem

    rows = list(
        db.scalars(
            select(Notification)
            .where(Notification.user_id == user.id)
            .order_by(Notification.created_at.desc())
            .limit(limit)
        )
    )
    total = db.scalar(
        select(func.count(Notification.id)).where(Notification.user_id == user.id)
    ) or 0

    ids = [row.id for row in rows]
    items_by_notification: dict[int, list] = {}
    if ids:
        for item, article in db.execute(
            select(NotificationItem, Article)
            .join(Article, Article.id == NotificationItem.article_id)
            .where(NotificationItem.notification_id.in_(ids))
        ):
            items_by_notification.setdefault(item.notification_id, []).append(
                schemas.AlertItemOut(article_id=article.id, title=article.display_title)
            )

    # Email is "on" when either kind may go and the address is not
    # suppressed; the settings page shows the same three facts separately.
    enabled = (
        (user.digest_enabled or user.immediate_alerts_enabled)
        and user.email_suppressed_at is None
    )
    return schemas.AlertsOut(
        items=[
            schemas.AlertOut(
                id=row.id,
                kind=row.kind.value,
                subject=row.subject,
                item_count=row.item_count,
                status=row.status.value,
                sent_at=row.sent_at,
                items=items_by_notification.get(row.id, []),
            )
            for row in rows
        ],
        total=total,
        email_enabled=bool(enabled),
        digest_hour=user.digest_hour if user.digest_enabled else None,
    )


@router.get("/newsletters", response_model=schemas.NewslettersOut)
def newsletters(
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
    limit: int = Query(30, ge=1, le=200),
):
    """The digest as it stands: when the next one goes, what it would carry
    if it went now (composed by the sender's own function and rendered by
    the email templates, so the screen and the inbox cannot disagree), and
    the issues already sent. Reading the preview claims nothing."""
    from app.users import newsletters as module

    data = module.build(db, user, limit=limit)
    return schemas.NewslettersOut(
        schedule=schemas.NewsletterScheduleOut(
            enabled=data.schedule.enabled,
            hour=data.schedule.hour,
            next_at=data.schedule.next_at,
            suppressed=data.schedule.suppressed,
            suppressed_reason=data.schedule.suppressed_reason,
        ),
        next=(
            schemas.NextIssueOut(
                subject=data.next.subject,
                item_count=data.next.item_count,
                urgent_count=data.next.urgent_count,
                finding_count=data.next.finding_count,
                html=data.next.html,
                window_days=data.next.window_days,
            )
            if data.next is not None
            else None
        ),
        issues=[_issue_out(issue) for issue in data.issues],
        total=data.total,
    )


@router.get("/newsletters/{notification_id}", response_model=schemas.RebuiltIssueOut)
def newsletter_issue(
    notification_id: int,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """One past issue, rebuilt from the record of what it carried. Another
    reader's issue is a 404, not a 403: the id is a sequential integer and
    "exists but not yours" is itself an answer."""
    from app.users import newsletters as module

    data = module.rebuild(db, user, notification_id)
    if data is None:
        raise HTTPException(status_code=404, detail="No such issue.")
    return schemas.RebuiltIssueOut(
        issue=_issue_out(data.issue), html=data.html, note=data.note, missing=data.missing
    )


@router.get("/sources", response_model=schemas.SourcesOut)
def sources(
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
    days: int = Query(default=None, description="Window for the counts."),
    q: str | None = Query(default=None, max_length=80),
):
    """Which publications the product reads, how each is doing in one
    word, and how much of what each published reached this reader. The
    operator's view of the same rows is the admin monitor."""
    from app.users import sources as module

    data = module.build(db, user, days=module.window_for(days), q=q)
    return schemas.SourcesOut(
        items=[
            schemas.SourceEntryOut(
                id=entry.id,
                name=entry.name,
                domain=entry.domain,
                tier=entry.tier,
                category=entry.category,
                language=entry.language,
                method=entry.method,
                state=entry.state,
                last_new_item_at=entry.last_new_item_at,
                published=entry.published,
                reached=entry.reached,
                latest_article_id=entry.latest_article_id,
                latest_title=entry.latest_title,
                latest_published_at=entry.latest_published_at,
            )
            for entry in data.items
        ],
        summary=schemas.SourcesSummaryOut(
            total=data.summary.total,
            collecting=data.summary.collecting,
            quiet=data.summary.quiet,
            reached_from=data.summary.reached_from,
        ),
        window_days=data.window_days,
        window_choices=list(module.WINDOW_CHOICES),
        silent_after_days=data.silent_after_days,
    )


@router.get("/monitoring", response_model=schemas.MonitoringOut)
def monitoring(
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
    days: int = Query(default=None, description="Window for the counts."),
):
    """The six matching rules as this reader's: what each watches, how
    often it fired, and which values fired most."""
    from app.users import monitoring as module

    data = module.build(db, user, days=module.window_for(days))
    return schemas.MonitoringOut(
        rules=[
            schemas.MonitoringRuleOut(
                reason=rule.reason,
                terms=rule.terms,
                default_terms=rule.default_terms,
                matched=rule.matched,
                top=[schemas.RuleHitOut(value=hit.value, count=hit.count) for hit in rule.top],
                edit_at=rule.edit_at,
            )
            for rule in data.rules
        ],
        total=data.total,
        window_days=data.window_days,
        window_choices=list(module.WINDOW_CHOICES),
        keywords_text=data.keywords_text,
        industry_label=data.industry_label,
    )


# -- exports -------------------------------------------------------------------

EXPORTS = ("feed", "prices", "estimates")


@router.get("/export/{kind}.csv")
def export_csv(kind: str, user: User = Depends(require_api_user), db: Session = Depends(get_db)):
    """The feed, the prices or the estimates as a CSV the reader keeps.

    The same rows the pages show, both ends of every range, a link back to
    each source. A file download, so the browser saves it under a dated name.
    """
    from app.alerts.render import base_url
    from app.users import export

    if kind not in EXPORTS:
        raise HTTPException(status_code=404, detail="No such export.")
    if kind == "feed":
        body = export.feed_csv(db, user, base_url())
    elif kind == "prices":
        body = export.prices_csv(db, user)
    else:
        body = export.estimates_csv(db, user)
    stamp = dt.date.today().isoformat()
    return Response(
        content="﻿" + body,  # a byte-order mark so Excel reads UTF-8
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="marketgrind-{kind}-{stamp}.csv"',
            "Cache-Control": "no-store",
        },
    )


#: The feed filters a saved search may carry; anything else is dropped.
SAVED_FILTER_KEYS = ("topic", "urgency", "unread", "saved")


@router.get("/saved-searches", response_model=list[schemas.SavedSearchOut])
def saved_searches(user: User = Depends(require_api_user), db: Session = Depends(get_db)):
    """The feed searches this business saved, by name."""
    from app.models.matching import SavedSearch

    rows = db.scalars(select(SavedSearch).where(SavedSearch.user_id == user.id).order_by(SavedSearch.name))
    return [
        schemas.SavedSearchOut(id=row.id, name=row.name, query=row.query, filters=row.filters or {})
        for row in rows
    ]


@router.post("/saved-searches", response_model=schemas.SavedSearchOut, dependencies=[Depends(require_csrf)])
def save_search(
    body: schemas.SavedSearchIn, user: User = Depends(require_api_user), db: Session = Depends(get_db)
):
    """Keep a feed search to reopen. A name already used is replaced."""
    from app.models.matching import SavedSearch

    name = body.name.strip()[:120]
    filters = {key: str(body.filters[key])[:40] for key in SAVED_FILTER_KEYS if body.filters.get(key)}
    row = db.scalar(select(SavedSearch).where(SavedSearch.user_id == user.id, SavedSearch.name == name))
    if row is None:
        count = db.scalar(select(func.count(SavedSearch.id)).where(SavedSearch.user_id == user.id)) or 0
        if count >= 30:
            raise HTTPException(status_code=422, detail="You can keep up to 30 saved searches.")
        row = SavedSearch(user_id=user.id, name=name)
        db.add(row)
    row.query = (body.query or "").strip()[:200] or None
    row.filters = filters
    db.commit()
    return schemas.SavedSearchOut(id=row.id, name=row.name, query=row.query, filters=row.filters or {})


@router.post("/saved-searches/{search_id}/delete", response_model=schemas.OkOut, dependencies=[Depends(require_csrf)])
def delete_saved_search(search_id: int, user: User = Depends(require_api_user), db: Session = Depends(get_db)):
    from app.models.matching import SavedSearch

    row = db.get(SavedSearch, search_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status_code=404, detail="No such saved search.")
    db.delete(row)
    db.commit()
    return schemas.OkOut(message="Saved search removed.")


@router.post("/monitoring/keywords/add", response_model=schemas.KeywordsOut, dependencies=[Depends(require_csrf)])
def add_monitoring_keyword(
    body: schemas.KeywordAddIn, user: User = Depends(require_api_user), db: Session = Depends(get_db)
):
    """Watch one more term: items that name it reach the feed from now on,
    and recent ones are matched straight away."""
    from app.alerts.matching import match_for_user
    from app.users import monitoring as module

    existing = (user.profile.monitoring_keywords if user.profile else None) or ""
    terms = module.save_keywords(db, user, f"{existing}, {body.term}")
    matched = match_for_user(db, user)
    return schemas.KeywordsOut(
        terms=terms, matched=matched,
        message=f"Watching \u201c{body.term.strip()}\u201d." + (f" {matched} item(s) now match." if matched else ""),
    )


@router.post(
    "/monitoring/keywords",
    response_model=schemas.KeywordsOut,
    dependencies=[Depends(require_csrf)],
)
def save_monitoring_keywords(
    body: schemas.KeywordsIn,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """Replace the terms we watch headlines for. Re-matches afterwards,
    like every other form that changes what a reader matches on."""
    from app.alerts.matching import match_for_user
    from app.users import monitoring as module

    terms = module.save_keywords(db, user, body.keywords)
    matched = match_for_user(db, user)
    kept = f"Watching {len(terms)} term{'' if len(terms) == 1 else 's'}."
    return schemas.KeywordsOut(
        terms=terms,
        matched=matched,
        message=f"{kept} {matched} more item(s) now match." if matched else kept,
    )


def _issue_out(issue) -> schemas.IssueOut:
    return schemas.IssueOut(
        id=issue.id,
        subject=issue.subject,
        status=issue.status,
        sent_at=issue.sent_at,
        item_count=issue.item_count,
    )


@router.get("/analysis/market", response_model=schemas.MarketAnalysisOut)
def market_analysis(
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
    days: int = Query(default=None, description="How far back to read."),
):
    """What reached this reader in the window, numbered, and the brief if
    one has been written. A GET calls no model."""
    from app.users import market_analysis as module

    data = module.analyse(db, user, days=module.window_for(days), write=False)
    return serialise.market_analysis(data, module.WINDOW_CHOICES)


@router.post(
    "/analysis/market",
    response_model=schemas.MarketAnalysisOut,
    dependencies=[Depends(require_csrf)],
)
def write_market_analysis(
    body: schemas.CompetitiveAnalysisIn,
    user: User = Depends(require_llm_budget),
    db: Session = Depends(get_db),
):
    """Write the market brief. A POST because it spends money; cached a
    fortnight per reader, window and set of articles."""
    from app.users import market_analysis as module

    data = module.analyse(db, user, days=module.window_for(body.days), write=True)
    return serialise.market_analysis(data, module.WINDOW_CHOICES)


@router.get("/opportunities", response_model=schemas.OpportunitiesOut)
def opportunities(
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
    days: int = Query(default=None, description="How far back to read."),
):
    """What is working in this reader's favour: savings, tenders, and
    rivals' own disruption notices. Reads only; nothing is estimated here
    that was not estimated when its article was analysed."""
    from app.users import opportunities as opportunities_module

    window = opportunities_module.window_for(days)
    data = opportunities_module.build(db, user, days=window)
    return serialise.opportunities(data, window, opportunities_module.WINDOW_CHOICES)


@router.get("/markets", response_model=schemas.MarketsOut)
def markets(
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
    days: int = Query(default=None, description="How far back to read."),
):
    """Each industry's window, as counts of what was published.

    Every industry the product knows, the reader's own first. Counts of
    articles on the topics an industry follows, the latest of them, and
    the printed figures for what it buys -- never a score or an outlook.
    """
    from app.users import markets as markets_module

    window = markets_module.window_for(days)
    rows = markets_module.overview(db, user, days=window)
    return schemas.MarketsOut(
        items=[serialise.market(row) for row in rows],
        window_days=window,
        window_choices=list(markets_module.WINDOW_CHOICES),
        mine=markets_module.reader_industry(user),
    )


@router.get("/companies", response_model=schemas.CompaniesOut)
def companies(
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
    days: int = Query(default=None, description="How far back to read."),
    q: str | None = Query(default=None, max_length=120),
    scope: str = Query(default="mine", description="mine: in reporting that concerns you; all: everyone named."),
):
    """Companies named in reporting that concerns this reader, most
    mentioned first -- or, with scope=all, everyone the press named.

    The competitors page is what this reader chose to watch; this is who
    the press is writing about, whether or not anyone watches them. Each
    row says if the reader already does.
    """
    from app.users import companies as companies_module

    window = companies_module.window_for(days)
    chosen = scope if scope in companies_module.SCOPES else "mine"
    return schemas.CompaniesOut(
        items=[
            serialise.company_entry(entry)
            for entry in companies_module.directory(db, user, days=window, q=q, scope=chosen)
        ],
        scope=chosen,
        window_days=window,
        window_choices=list(companies_module.WINDOW_CHOICES),
        q=q or None,
    )


@router.post("/companies/from-url", response_model=schemas.CompetitorOut, dependencies=[Depends(require_csrf)])
def watch_from_url(
    body: schemas.CompanyFromUrlIn,
    request: Request,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """Watch the company a website belongs to, named as the site names itself."""
    from app.api.v1.deps import person_of
    from app.competitors import quick_add
    from app.models.enums import CompanyRelationship
    from app.users.teams import record as _audit

    try:
        relationship = CompanyRelationship(body.relationship)
    except ValueError:
        raise HTTPException(status_code=422, detail="Unknown relationship.") from None
    try:
        company = quick_add.from_url(db, user, body.url, relationship)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    _audit(db, user, person_of(request, user), "watched a company", {"company": company.name})
    return serialise.competitor(company)


@router.post("/companies/import", response_model=schemas.CompanyImportOut, dependencies=[Depends(require_csrf)])
def import_companies(
    body: schemas.CompanyImportIn,
    request: Request,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """Watch every company in a CSV: name, and optionally website and relationship."""
    from app.api.v1.deps import person_of
    from app.competitors import quick_add
    from app.users.teams import record as _audit

    result = quick_add.import_csv(db, user, body.csv)
    if result.added or result.updated:
        _audit(db, user, person_of(request, user), "imported companies",
               {"company": f"{len(result.added)} added, {len(result.updated)} updated"})
    return schemas.CompanyImportOut(
        added=result.added, updated=result.updated,
        skipped=[{"line": line, "reason": reason} for line, reason in result.skipped],
    )


@router.post(
    "/companies/watch",
    response_model=schemas.CompetitorOut,
    dependencies=[Depends(require_csrf)],
)
def watch_company(
    body: schemas.WatchCompanyIn,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """Start watching a company the directory named.

    The relationship is the reader's answer, not ours: a supplier winning
    a contract reads differently from a rival winning one, and only they
    know which this is.
    """
    from app.models.enums import CompanyRelationship
    from app.users import companies as companies_module

    try:
        relationship = CompanyRelationship(body.relationship)
    except ValueError:
        raise HTTPException(status_code=422, detail="Unknown relationship.") from None
    try:
        row = companies_module.watch(db, user, body.name, relationship)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return serialise.competitor(row)


@router.get("/events/{article_id}", response_model=schemas.EventOut)
def event_detail(
    article_id: int,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """One development in full: its figures, and what it may cost this reader.

    404 for an article that exists but is not this user's, exactly as the HTML
    page does -- otherwise the feed becomes a way to find out what other
    people were sent.
    """
    from app.impact import engine as impact_engine
    from app.users import feed as feed_module

    item = feed_module.one(db, user, article_id)
    if item is None:
        raise HTTPException(status_code=404, detail="No such alert.")

    feed_module.mark_read(db, item)
    estimate = (
        impact_engine.estimate_for(db, user, item.article)
        if impact_engine.quantifiable(item.article.effective_topic)
        else None
    )
    from app.analysis import implications

    reading = implications.for_user(db, user, item.article)
    return serialise.event(item.article, item.match, estimate, with_facts=True, reading=reading)


@router.post(
    "/events/{article_id}/save",
    response_model=schemas.OkOut,
    dependencies=[Depends(require_csrf)],
)
def toggle_save(
    article_id: int,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    from app.users import feed as feed_module

    item = feed_module.one(db, user, article_id)
    if item is None:
        raise HTTPException(status_code=404, detail="No such alert.")
    saved = feed_module.toggle_bookmark(db, item)
    return schemas.OkOut(ok=True, message="Saved." if saved else "Removed from saved.")


@router.get("/city-prices", response_model=schemas.CityPricesOut)
def city_prices(
    item: str | None = Query(None, max_length=200),
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """One item's price across cities, as PBS published it, cheapest first."""
    from app import city_prices as module

    markets = set(user.profile.market_codes if user.profile else (countries.DEFAULT_COUNTRY,))
    if "PK" not in markets:
        return schemas.CityPricesOut(
            source_name=module.SOURCE_NAME,
            note="City-by-city prices come from Pakistan's statistics bureau; no source of this kind is verified for your markets yet.",
        )
    when, names = module.items(db)
    if when is None:
        return schemas.CityPricesOut(source_name=module.SOURCE_NAME)
    chosen = item if item in names else ("Wheat Flour Bag" if "Wheat Flour Bag" in names else names[0])
    rows = module.compare(db, chosen)
    city = (user.profile.primary_city or "").strip() if user.profile else ""
    yours = next((row.city for row in rows if row.city.lower() == city.lower()), None)
    return schemas.CityPricesOut(
        collected_on=when, items=names, item=chosen, unit=rows[0].unit if rows else None,
        rows=[
            schemas.CityPriceOut(city=row.city, low=float(row.low), average=float(row.average), high=float(row.high))
            for row in rows
        ],
        your_city=yours, source_name=module.SOURCE_NAME,
        release_url=rows[0].release_url if rows else None, file_url=rows[0].file_url if rows else None,
    )


@router.get("/freshness", response_model=schemas.FreshnessOut)
def freshness(user: User = Depends(require_api_user), db: Session = Depends(get_db)):
    """When the reader's data last changed. Three small max() queries."""
    from sqlalchemy import func

    from app.models.content import Article, ExtractedFact
    from app.models.matching import Match
    from app.models.source import Source

    markets = list(user.profile.market_codes if user.profile else (countries.DEFAULT_COUNTRY,))
    checked = db.scalar(
        select(func.max(Source.last_success_at)).where(Source.country.in_(markets), Source.enabled.is_(True))
    )
    feed_at = db.scalar(select(func.max(Match.matched_at)).where(Match.user_id == user.id))
    prices_at = db.scalar(
        select(func.max(Article.fetched_at))
        .join(ExtractedFact, ExtractedFact.article_id == Article.id)
        .join(Source, Source.id == Article.source_id)
        .where(Source.country.in_(markets), ExtractedFact.new_value.is_not(None))
    )
    return schemas.FreshnessOut(sources_checked_at=checked, feed_updated_at=feed_at, prices_updated_at=prices_at)


@router.post(
    "/events/{article_id}/feedback",
    response_model=schemas.FeedbackIn,
    dependencies=[Depends(require_csrf)],
)
def item_feedback(
    article_id: int,
    body: schemas.FeedbackIn,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """Useful, Not relevant, or neither. Counted per rule; never trains anything."""
    from app.users import feed as feed_module
    from app.users import relevance

    item = feed_module.one(db, user, article_id)
    if item is None:
        raise HTTPException(status_code=404, detail="No such alert.")
    try:
        verdict = relevance.set_feedback(db, item.match, body.verdict)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return schemas.FeedbackIn(verdict=verdict)


@router.post("/events/{article_id}/note", response_model=schemas.NoteOut, dependencies=[Depends(require_csrf)])
def item_note(
    article_id: int, body: schemas.NoteIn, user: User = Depends(require_api_user), db: Session = Depends(get_db)
):
    """The team's note and tags on one item."""
    from app.users import feed as feed_module
    from app.users import notes

    item = feed_module.one(db, user, article_id)
    if item is None:
        raise HTTPException(status_code=404, detail="No such alert.")
    notes.save_item(db, item.match, body.note, body.tags)
    return schemas.NoteOut(note=item.match.note, tags=item.match.tags or [])


@router.get("/competitors/{company_id}/note", response_model=schemas.NoteOut)
def company_note(company_id: int, user: User = Depends(require_api_user), db: Session = Depends(get_db)):
    company = _own_company(db, user, company_id)
    return schemas.NoteOut(note=company.reader_note, tags=company.tags or [])


@router.post("/competitors/{company_id}/note", response_model=schemas.NoteOut, dependencies=[Depends(require_csrf)])
def save_company_note(
    company_id: int, body: schemas.NoteIn, user: User = Depends(require_api_user), db: Session = Depends(get_db)
):
    """The team's note and tags on one watched company."""
    from app.users import notes

    company = _own_company(db, user, company_id)
    notes.save_company(db, company, body.note, body.tags)
    return schemas.NoteOut(note=company.reader_note, tags=company.tags or [])


@router.get("/team/people", response_model=list[schemas.PersonOut])
def team_people(request: Request, user: User = Depends(require_api_user), db: Session = Depends(get_db)):
    """Teammates this person can share with."""
    from app.api.v1.deps import person_of
    from app.users import notes

    return [
        schemas.PersonOut(id=row.id, email=row.email, name=row.full_name or None)
        for row in notes.teammates(db, user, person_of(request, user))
    ]


@router.post("/shares", response_model=schemas.OkOut, dependencies=[Depends(require_csrf)])
def share_with_teammate(
    body: schemas.ShareIn, request: Request, user: User = Depends(require_api_user), db: Session = Depends(get_db)
):
    """Share an item or a company with a teammate, with a comment."""
    from app.alerts.outbound import send_alert
    from app.api.v1.deps import person_of
    from app.users import feed as feed_module
    from app.users import notes

    if body.article_id is not None and feed_module.one(db, user, body.article_id) is None:
        raise HTTPException(status_code=404, detail="No such alert.")
    if body.company_id is not None:
        _own_company(db, user, body.company_id)
    try:
        notes.share(
            db, user, person_of(request, user), body.to_id, body.comment or "",
            article_id=body.article_id, company_id=body.company_id,
            send=lambda db, to, subject, lines, link: send_alert(db, to, subject, lines, link=link),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return schemas.OkOut(message="Shared.")


@router.get("/shares", response_model=list[schemas.ShareOut])
def shared_with_me(person: User = Depends(require_person), db: Session = Depends(get_db)):
    """What teammates shared with this person, unread first."""
    from app.users import notes

    return [
        schemas.ShareOut(
            id=row.id, from_email=row.from_email, title=title, href=href, comment=row.comment,
            created_at=row.created_at, read=row.read_at is not None,
        )
        for row, title, href in notes.received(db, person)
    ]


@router.post("/shares/{share_id}/read", response_model=schemas.OkOut, dependencies=[Depends(require_csrf)])
def share_read(share_id: int, person: User = Depends(require_person), db: Session = Depends(get_db)):
    from app.users import notes

    if not notes.mark_read(db, person, share_id):
        raise HTTPException(status_code=404, detail="No such share.")
    return schemas.OkOut(message="Marked read.")


def _relevance_out(db: Session, user: User) -> schemas.RelevanceOut:
    from app.users import relevance

    return schemas.RelevanceOut(
        mutes=[
            schemas.MuteOut(id=row.id, kind=row.kind, label=row.label, created_at=row.created_at)
            for row in relevance.active_mutes(db, user.id)
        ],
        rules=[
            schemas.RuleWeightOut(
                reason=row.reason.value, label=row.label, useful=row.useful,
                not_relevant=row.not_relevant, weight=round(row.weight, 3), turned_down=row.turned_down,
            )
            for row in relevance.rule_weights(db, user.id)
        ],
        min_votes=relevance.MIN_VOTES,
        turn_down_below=relevance.TURN_DOWN_BELOW,
    )


@router.get("/relevance", response_model=schemas.RelevanceOut)
def relevance_status(user: User = Depends(require_api_user), db: Session = Depends(get_db)):
    """What this business muted, and how each matching rule is judged."""
    return _relevance_out(db, user)


@router.post("/mutes", response_model=schemas.RelevanceOut, dependencies=[Depends(require_csrf)])
def add_mute(
    body: schemas.MuteIn, request: Request, user: User = Depends(require_api_user), db: Session = Depends(get_db)
):
    from app.api.v1.deps import person_of
    from app.users import relevance
    from app.users.teams import record as _audit

    try:
        row = relevance.mute(db, user, body.kind, body.value, body.label)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    _audit(db, user, person_of(request, user), f"muted a {row.kind}", {"company": row.label})
    return _relevance_out(db, user)


@router.post("/mutes/{mute_id}/undo", response_model=schemas.RelevanceOut, dependencies=[Depends(require_csrf)])
def undo_mute(mute_id: int, user: User = Depends(require_api_user), db: Session = Depends(get_db)):
    from app.users import relevance

    if not relevance.undo(db, user, mute_id):
        raise HTTPException(status_code=404, detail="No such mute.")
    return _relevance_out(db, user)


@router.post("/rules/{reason}/reset", response_model=schemas.RelevanceOut, dependencies=[Depends(require_csrf)])
def reset_rule(reason: str, user: User = Depends(require_api_user), db: Session = Depends(get_db)):
    from app.users import relevance

    try:
        relevance.reset_rule(db, user, reason)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="No such rule.") from exc
    return _relevance_out(db, user)


# -- what a business depends on ----------------------------------------------


@router.get("/dependencies", response_model=schemas.DependenciesOut)
def dependencies_list(
    range_key: str = Query("3m", alias="range"),
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """Everything this business buys or pays for, with or without a price.

    The list and the prices are separate questions. An earlier version
    rendered only the dependencies we happened to hold a figure for, so a
    Lahore construction company saw cement and diesel and concluded we did
    not know what a builder buys. Every row is returned; `observations` says
    which of them have a series behind them.
    """
    from app.business import catalogue, dependencies as deps, industries

    rows = deps.ensure(db, user)
    found = deps.summarise(db, user, range_key)
    profile = user.profile
    industry = profile.industry if profile else None

    items = [serialise.dependency(row, found.get(row.slug)) for row in rows]
    held = {row.slug for row in rows}
    available = [
        schemas.DependencyOut(
            slug=item.slug, label=item.label, category=item.category,
            unit=item.unit or None, source="industry", enabled=False,
        )
        for item in catalogue.for_industry(industry, profile.country if profile else None)
        if item.slug not in held
    ]

    return schemas.DependenciesOut(
        industry=industry,
        industry_label=industries.label_for(industry),
        range_key=range_key if range_key in deps.RANGES else deps.DEFAULT_RANGE,
        ranges=list(deps.RANGES),
        items=items,
        available=available,
    )


@router.get("/dependencies/{slug}", response_model=schemas.DependencyHistoryOut)
def dependency_history(
    slug: str,
    range_key: str = Query("3m", alias="range"),
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """One dependency's price over time.

    Scoped to the caller's own list: a slug they have dismissed, or never
    had, is a 404 rather than a free read of the catalogue. An empty `points`
    is a 200 -- "we have collected no price for this yet" is an answer, and
    the client renders it as one.
    """
    from app.business import dependencies as deps

    row = next((item for item in deps.ensure(db, user) if item.slug == slug), None)
    if row is None:
        raise HTTPException(status_code=404, detail="Not one of your dependencies.")

    found = deps.history(db, slug, range_key, row.label, row.unit or "", deps.markets_of(user))
    return serialise.dependency_history(found, list(deps.RANGES))


@router.post(
    "/dependencies/{slug}",
    response_model=schemas.OkOut,
    dependencies=[Depends(require_csrf)],
)
def toggle_dependency(
    slug: str,
    body: schemas.DependencyToggleIn,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """Keep or dismiss one dependency.

    A dismissed row is kept and disabled rather than deleted, so re-adding it
    restores what we knew about it instead of starting again.
    """
    from app.business import dependencies as deps

    if not deps.set_enabled(db, user, slug, body.enabled):
        raise HTTPException(status_code=404, detail="Not one of your dependencies.")
    return schemas.OkOut(
        ok=True, message="Added back." if body.enabled else "Removed from your list."
    )


@router.post(
    "/dependencies",
    response_model=schemas.DependencyOut,
    dependencies=[Depends(require_csrf)],
)
def add_dependency(
    body: schemas.DependencyAddIn,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """Add something they buy that our industry table did not think of.

    Matched against the catalogue first, so typing "sariya" revives the steel
    entry -- which the price lookup knows how to search for -- rather than
    creating a second row it knows nothing about.
    """
    from app.business import dependencies as deps

    deps.ensure(db, user)
    row = deps.add(db, user, body.label)
    if row is None:
        raise HTTPException(status_code=422, detail="Give it a name of two letters or more.")

    return serialise.dependency(row, deps.history(db, row.slug, deps.DEFAULT_RANGE,
                                                  row.label, row.unit or "",
                                                  deps.markets_of(user)))


# -- competitors -------------------------------------------------------------


@router.get("/competitors", response_model=schemas.CompetitorsOut)
def competitors(
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
    days: int = Query(default=None, description="How far back to read."),
    sort: str = Query(default="newest", pattern="^(newest|oldest)$"),
):
    """Who is being watched, and what they have been reported doing.

    `days` is clamped to the offered choices rather than taken literally: it
    reaches a date comparison, and an arbitrary number from a query string is
    a table scan somebody typed by accident. An unrecognised value falls back
    to the default rather than erroring -- a stale bookmark should show a
    page, not a 422.
    """
    from app.competitors import discovery, timeline
    from app.config import get_settings

    window = timeline.window_for(days)

    rows = timeline.summary_rows(db, user)
    developments = timeline.recent_for_user(
        db, user, days=window, oldest_first=sort == "oldest"
    )

    return schemas.CompetitorsOut(
        confirmed=[
            serialise.competitor(row.company, row.mentions, row.developments, row.latest)
            for row in rows
        ],
        suggested=[serialise.competitor(company) for company in discovery.pending(db, user)],
        developments=[
            serialise.development(item, article, company)
            for item, company, article in developments
        ],
        discovery_available=bool(get_settings().groq_api_key.get_secret_value()),
        window_days=window,
        window_choices=list(timeline.WINDOW_CHOICES),
        sort=sort,
        # Only when there is nothing to show. A limitation printed beside
        # results is noise; printed instead of them it is the answer.
        developments_limitation=(
            "" if developments else timeline.why_nothing_yet(db, user, window)
        ),
    )


@router.get("/competitors/{company_id}", response_model=schemas.CompetitorOut)
def competitor_detail(
    company_id: int,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    from app.competitors import timeline

    company = _own_company(db, user, company_id)
    out = serialise.competitor(company)
    rows = timeline.for_company(db, company)
    out.development_count = len(rows)
    out.latest = serialise.development(*rows[0]) if rows else None
    return out


@router.get(
    "/competitors/{company_id}/developments",
    response_model=list[schemas.DevelopmentOut],
)
def competitor_developments(
    company_id: int,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    from app.competitors import timeline

    company = _own_company(db, user, company_id)
    return [
        serialise.development(item, article)
        for item, article in timeline.for_company(db, company)
    ]


@router.get(
    "/competitors/{company_id}/social",
    response_model=schemas.CompetitorSocialOut,
)
def competitor_social(
    company_id: int,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """A competitor's verified accounts, and what has been read from them.

    Returns the limitations as prominently as the posts, because for most
    companies the limitations *are* the answer: three of the five platforms
    forbid or charge for reading another company's page, and an empty panel
    that does not say which is the failure this endpoint exists to avoid.

    Reads only. Discovery and collection both touch the network and belong
    behind a command rather than a page load, which is the same rule the
    dashboard already follows for Groq.
    """
    from app.competitors import notices as company_notices
    from app.models.social import SocialPost
    from app.social import analyse as social_analyse
    from app.social import collect as social_collect
    from app.social import discovery as social_discovery
    from app.social import engagement as social_engagement

    company = _own_company(db, user, company_id)
    profiles = social_discovery.for_company(db, company)
    notices = company_notices.recent_for_company(db, company)

    counts = dict(
        db.execute(
            select(SocialPost.profile_id, func.count(SocialPost.id))
            .where(SocialPost.profile_id.in_([profile.id for profile in profiles]))
            .group_by(SocialPost.profile_id)
        ).all()
    ) if profiles else {}

    posts = social_collect.recent(db, company)
    findings = social_analyse.recent(db, company)

    out = schemas.CompetitorSocialOut(
        company_id=company.id,
        profiles=[
            serialise.social_profile(row, counts.get(row.id, 0)) for row in profiles
        ],
        posts=[serialise.social_post(row) for row in posts],
        findings=[serialise.social_finding(row) for row in findings],
        # Arithmetic over the posts just fetched, so this costs no query and
        # no model call -- which is why it can run on a page load at all.
        engagement=serialise.engagement(social_engagement.summarise(posts)),
        notices=[serialise.company_notice(row) for row in notices],
    )

    # The collector does not record a pass that found nothing, so from here
    # "never read" and "read and quiet" are one state. Said as such rather
    # than picking the kinder one.
    if not notices:
        out.notices_limitation = (
            "We have no website for them, so there is no page to read notices from."
            if not company.website
            else "Nothing from their website yet: either it carried no notice "
            "when it was last read, or it has not been read."
        )

    # Three states look identical from an empty findings list, and only one
    # of them is anybody's to act on. Saying which is the same rule the
    # per-account limitations already follow.
    if not findings:
        if not posts:
            out.findings_limitation = (
                "Nothing has been collected to read yet."
            )
        elif any(post.analysed_at is None for post in posts):
            out.findings_limitation = (
                "Posts have been collected but not yet analysed."
            )
        else:
            out.findings_limitation = (
                "Their recent posts have been analysed and none of them "
                "announced anything -- advertisements, greetings and brand "
                "videos, which is most of what a channel carries."
            )

    if not profiles:
        out.limitation = (
            "No social accounts have been verified for this company. We only "
            "record an account when their own website links to it; "
            + (
                "we have no website for them."
                if not company.website
                else "theirs links none."
            )
        )
    return out


@router.post(
    "/competitors/{company_id}/undo-dismiss",
    response_model=schemas.OkOut,
    dependencies=[Depends(require_csrf)],
)
def undo_dismiss_competitor(
    company_id: int,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """Take back "Not a competitor": the name is a suggestion again."""
    from app.competitors import discovery

    company = _own_company(db, user, company_id)
    if not discovery.undo_dismissal(db, company):
        raise HTTPException(status_code=409, detail="Only a dismissal can be undone.")
    return schemas.OkOut(ok=True, message=f"{company.name} is a suggestion again.")


@router.post(
    "/competitors/{company_id}/decide",
    response_model=schemas.OkOut,
    dependencies=[Depends(require_csrf)],
)
def decide_competitor(
    request: Request,
    company_id: int,
    confirm: bool,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """Answer a suggestion. Until this runs, the name counts for nothing."""
    from app.competitors import discovery

    company = _own_company(db, user, company_id)
    discovery.decide(db, company, confirmed=confirm)
    from app.api.v1.deps import person_of
    from app.users.teams import record as _audit

    _audit(db, user, person_of(request, user), "confirmed a competitor" if confirm else "dismissed a suggestion",
           {"company": company.name})

    if not confirm:
        return schemas.OkOut(ok=True, message="We will not suggest that again.")

    # Confirming a competitor changes what this reader matches on, and the
    # articles that name them were collected before they said so. Without
    # this, agreeing to watch a rival means watching them from tomorrow --
    # and the reader who just told us who they compete with gets nothing back
    # for it until the next collection pass.
    from app.alerts.matching import match_for_user

    matched = match_for_user(db, user)

    return schemas.OkOut(
        ok=True,
        message=(
            f"Now watching {company.name} — {matched} recent item(s) name them."
            if matched
            else f"Now watching {company.name}."
        ),
    )


@router.post(
    "/competitors/{company_id}/website",
    response_model=schemas.OkOut,
    dependencies=[Depends(require_csrf)],
)
def set_competitor_website(
    company_id: int,
    body: schemas.CompanyWebsiteIn,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """The website for a company this reader watches, given by hand.

    Discovery finds most of them; this is for the ones it could not. The
    weekly check then verifies the page names the company, so a wrong
    address is caught rather than trusted.
    """
    from app.competitors import discovery

    company = _own_company(db, user, company_id)
    try:
        site = discovery.set_website(db, company, body.website)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return schemas.OkOut(
        ok=True,
        message=(
            f"We will read {site} for {company.name} from the next collection."
            if site
            else f"Website removed for {company.name}."
        ),
    )


@router.post(
    "/competitors/{company_id}/posts/check",
    response_model=schemas.LatestPostsOut,
    dependencies=[Depends(require_csrf)],
)
def check_latest_posts(
    company_id: int,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """One live Google search, through Gemini, for a competitor's latest
    public posts. The reader pressed the button; the answer goes back to
    them and is written nowhere.

    The session here is used only to find the company and confirm it is
    this reader's. `latest_posts` takes no session at all, which is how
    the rule "nothing from a grounded result is stored" is kept by shape
    rather than by discipline.
    """
    from app.social import platforms
    from app.social.search import latest_posts

    company = _own_company(db, user, company_id)
    report = latest_posts(
        user.id, company, country=user.profile.country if user.profile else None
    )
    return schemas.LatestPostsOut(
        company_id=company.id,
        checked_at=report.checked_at,
        posts=[
            schemas.LatestPostOut(
                platform=item.platform.value,
                platform_label=platforms.by_key(item.platform).label,
                url=item.url,
                account=None if item.handle in ("", "unknown") else item.handle,
                text=item.text,
                published_at=item.published_at,
                by_company=item.by_company,
                origin="search" if item.in_results else "model",
                origin_label="found by Google Search" if item.in_results else "model's own, unverified",
            )
            for item in report.found
        ],
        summary=report.summary,
        search_suggestions_html=report.search_entry_point,
        search_queries=report.queries,
        limitation=report.limitation,
        limited=report.limited,
    )


@router.post(
    "/competitors/suggest",
    response_model=schemas.OkOut,
    dependencies=[Depends(require_csrf)],
)
def suggest_competitors(
    user: User = Depends(require_llm_budget), db: Session = Depends(get_db)
):
    from app.competitors import discovery

    added = discovery.refresh(db, user)
    return schemas.OkOut(
        ok=bool(added),
        message=(
            f"{added} to look at. Nothing is watched until you say so."
            if added
            else "Nothing new to suggest."
        ),
    )


# -- onboarding --------------------------------------------------------------


def _watch_named(db: Session, user: User, competitors: str | None, suppliers: str | None) -> int:
    """Watch the companies a reader typed. Returns how many rows changed.

    A typed name is confirmed, not suggested -- nobody needs to be asked
    to agree with himself. When the name already exists as a *suggestion*
    it is confirmed in place rather than skipped: discovery starts the
    moment the industry is known and finishes before the form does, so
    the first account driven through onboarding typed "Gul Ahmed Textile
    Mills" and found it sitting unconfirmed under the model's suggestion
    of the same name, while the supplier it typed had vanished the same
    way. A reader's own answer outranks the model's question about it.
    A row the reader already confirmed is left alone.
    """
    import datetime as dt

    from app.models.enums import CompanyRelationship, WatchStatus
    from app.models.user import TrackedCompany
    from app.sources.normalize import normalize_company

    existing = {
        row.normalized_name: row
        for row in db.scalars(
            select(TrackedCompany).where(TrackedCompany.user_id == user.id)
        )
    }
    named = (
        [(name, CompanyRelationship.COMPETITOR) for name in (competitors or "").split(",")]
        + [(name, CompanyRelationship.SUPPLIER) for name in (suppliers or "").split(",")]
    )
    changed = 0
    for raw, relationship in named:
        name = raw.strip()
        key = normalize_company(name)
        if not key:
            continue
        row = existing.get(key)
        if row is None:
            row = TrackedCompany(
                user_id=user.id, name=name[:200], normalized_name=key[:200],
                status=WatchStatus.CONFIRMED, relationship_type=relationship,
            )
            db.add(row)
            existing[key] = row
            changed += 1
        elif row.status is not WatchStatus.CONFIRMED:
            row.status = WatchStatus.CONFIRMED
            row.relationship_type = relationship
            row.decided_at = dt.datetime.now(dt.UTC)
            row.enabled = True
            changed += 1
    return changed


def _merge_terms(*texts: str | None, limit: int = 2000) -> str:
    """Comma lists merged into one, each term once whatever its case."""
    seen: dict[str, str] = {}
    for text in texts:
        for part in (text or "").replace("\n", ",").split(","):
            term = part.strip()
            if term and term.lower() not in seen:
                seen[term.lower()] = term
    return ", ".join(seen.values())[:limit]



@router.post(
    "/onboarding", response_model=schemas.OkOut, dependencies=[Depends(require_csrf)]
)
def save_onboarding(
    body: schemas.OnboardingIn,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """Save the profile the progressive form collected.

    Validated here as well as in the browser, because a Zod schema is a
    courtesy to the person typing rather than a control -- nothing stops a
    client sending whatever it likes.

    Competitor discovery is deliberately *not* run from this request. It makes
    a model call that takes seconds, and the brief is explicit that dashboard
    loading must not depend on Groq. The client calls
    `POST /competitors/suggest` afterwards and can show its own progress.
    """
    import datetime as dt

    from app.business.industries import industry_by_slug
    from app.models.enums import BusinessSize, BusinessType, Topic
    from app.models.user import BusinessProfile, UserCity, UserTopic

    profile = user.profile or BusinessProfile(user_id=user.id, industry=body.industry)

    if body.full_name:
        user.full_name = body.full_name[:160]
    if body.company_name:
        user.company_name = body.company_name[:200]
    if body.phone:
        user.phone = body.phone[:40]

    # The market, before anything that depends on it. Omitted means Pakistan,
    # which is what every business signing up today is. A code we do not have,
    # or one we have but cannot collect sources for, is refused rather than
    # stored: accepting it would hand somebody a working profile and a feed
    # that stays permanently empty, with nothing on the page saying why.
    if body.country is not None:
        if not countries.is_launched(body.country):
            raise HTTPException(
                status_code=422,
                detail=(
                    f"{body.country!r} is not a market MarketGrind serves yet. "
                    "Available: "
                    + ", ".join(c.code for c in countries.launched_countries())
                ),
            )
        profile.country = body.country.strip().upper()
    elif not profile.country:
        profile.country = countries.DEFAULT_COUNTRY
    # Follows the country until a business tells us otherwise. There is no
    # form field for it yet, so deriving it is the only honest option -- and
    # the column exists precisely so an exporter can later disagree.
    profile.currency = countries.currency_for(profile.country)

    profile.industry = body.industry[:80]
    profile.description = body.description or None
    profile.website = body.website or None
    profile.primary_city = body.primary_city or None
    # The clock the business keeps: the one they chose, else their city's,
    # else their country's. Set here so the first digest already goes at
    # their hour rather than the server's.
    from app.timezones import is_real

    if body.timezone and is_real(body.timezone):
        profile.timezone = body.timezone.strip()
    elif not profile.timezone:
        profile.timezone = geo.timezone_for(profile.country, profile.primary_city)
    if body.markets:
        from app.api.v1.settings import set_markets

        set_markets(profile, body.markets)
    profile.main_products = body.products or None
    # Commodities and supply dependencies both describe *things* a business
    # buys or relies on, which is what matching reads, so they are merged.
    # Suppliers used to be merged in here too and are not any more: a
    # supplier is a company, and a company name in the commodity matcher
    # could never match a price. They become watched companies below.
    # Deduplicated, case-insensitively, keeping the first spelling: the
    # picker's "gas" and the free-text "Gas" are one thing, and the first
    # account driven through this form stored "gas, Electricity, gas".
    profile.main_materials = _merge_terms(body.commodities, body.supply_dependencies) or None
    profile.monitoring_keywords = body.keywords or None

    operations = {
        key: value
        for key, value in {
            "sub_industry": body.sub_industry,
            "target_customers": body.target_customers,
            "sales_model": body.sales_model,
            "target_markets": body.target_markets,
            "known_competitors": body.known_competitors,
            "suppliers": body.suppliers,
            "operating_regions": body.operating_regions,
            "areas": body.areas,
            "challenges": body.challenges,
            # What they are trying to achieve. Read by the profiler when it
            # reasons about opportunities; never matched on, because an
            # objective is not an event.
            "objectives": body.objectives,
        }.items()
        if value
    }
    profile.operations = operations or None

    if body.business_type:
        try:
            profile.business_type = BusinessType(body.business_type)
        except ValueError:
            pass
    if body.size:
        try:
            profile.size = BusinessSize(body.size)
        except ValueError:
            pass

    profile.onboarding_completed_at = dt.datetime.now(dt.UTC)
    if profile.id is None:
        db.add(profile)
    db.flush()

    # Nothing ticked means the industry's own topics stand in. Answering a
    # form and receiving an empty dashboard is the worst first week this
    # product could offer.
    wanted = {value for value in body.priorities if value}
    if not wanted:
        wanted = {topic.value for topic in industry_by_slug(body.industry).topics}

    existing = {
        row.topic.value: row
        for row in db.scalars(select(UserTopic).where(UserTopic.user_id == user.id))
    }
    for value in wanted:
        if value in existing:
            continue
        try:
            db.add(UserTopic(user_id=user.id, topic=Topic(value)))
        except ValueError:
            continue

    cities = [
        part.strip()
        for part in (
            f"{body.primary_city or ''},{body.operating_regions or ''},{body.areas or ''}"
        ).split(",")
        if part.strip()
    ]
    have = {
        row.city.lower()
        for row in db.scalars(select(UserCity).where(UserCity.user_id == user.id))
    }
    for city in cities:
        if city.lower() not in have:
            have.add(city.lower())
            db.add(UserCity(user_id=user.id, city=city[:120]))

    # Companies the user named themselves, competitors and suppliers alike.
    # Both are confirmed rather than suggested -- nobody needs to be asked to
    # agree with himself -- and both are stored with what they are to this
    # business, because a supplier winning a contract is a delivery that may
    # slip and a competitor winning the same one is a threat. The interface
    # cannot say which unless the row does.
    if body.known_competitors or body.suppliers:
        _watch_named(db, user, body.known_competitors, body.suppliers)

    db.commit()

    # Everything we have judged about this business was judged from the
    # profile they just rewrote. Keeping a cached reading of the old one would
    # mean the product quietly disagreeing with what they had just told it.
    from app.analysis import llm

    llm.invalidate(db, user.id)

    # And then fill their feed, before they ever see it empty.
    #
    # `match_attempted_at` is a global flag -- it means "offered to everybody
    # who existed when this was collected" -- so every article older than this
    # account is invisible to them and the overview they land on says nothing
    # has reached them. Which is true, and reads as "this product is empty".
    #
    # Pure database work against labels the model already wrote: no network,
    # no model call, nothing that makes them wait on Groq. Run here rather
    # than on the page load so that the overview is simply correct when it
    # arrives.
    from app.alerts.matching import match_for_user

    matched = match_for_user(db, user)

    # The dependency list was seeded the first time the overview opened,
    # before any of this was known. Fold in what they just told us.
    from app.business import dependencies

    dependencies.sync_profile(db, user)

    # The same form rewrites the industry and the materials the estimator
    # reads, so any estimate made before this save was made for a different
    # business. Arithmetic only.
    from app.impact.engine import refresh_for_user

    refresh_for_user(db, user)

    return schemas.OkOut(
        ok=True,
        message=(
            f"Saved. {matched} recent item(s) already match your business."
            if matched
            else "Saved."
        ),
    )


# -- the assistant -----------------------------------------------------------


@router.post(
    "/ask", response_model=schemas.AskOut, dependencies=[Depends(require_csrf)]
)
def ask(
    body: schemas.AskIn,
    user: User = Depends(require_llm_budget),
    db: Session = Depends(get_db),
):
    """Answered from this user's own rows. See app/business/assistant.py."""
    from app.business import assistant

    answer = assistant.ask(db, user, body.question)
    return schemas.AskOut(
        ok=answer.ok,
        answer=answer.text,
        confident=answer.confident,
        error=answer.error,
        sources=[
            schemas.AskSourceOut(
                index=index,
                article_id=article.id,
                title=article.display_title,
                source_name=article.source.name if article.source else None,
                published_at=article.published_at or article.fetched_at,
            )
            for index, article in answer.sources
        ],
    )


@router.get("/ask/suggestions", response_model=list[str])
def ask_suggestions(user: User = Depends(require_api_user)):
    from app.business import assistant

    return list(assistant.SUGGESTED_QUESTIONS)


# -- helpers -----------------------------------------------------------------


def _own_company(db: Session, user: User, company_id: int):
    """A company, if it belongs to this user. 404 otherwise.

    Every competitor route goes through here. A watchlist is a list of who a
    business considers a rival, which is not a thing to leak to anybody who
    can guess an integer.
    """
    from app.models.user import TrackedCompany

    company = db.get(TrackedCompany, company_id)
    if company is None or company.user_id != user.id:
        raise HTTPException(status_code=404, detail="No such company.")
    return company

# -- the settings forms ------------------------------------------------------
#
# Included here rather than mounted separately in app/main.py, and the reason
# is a test. tests/test_api.py derives the list of routes it checks for
# authentication and CSRF from this router object, precisely so that the list
# cannot go stale. A second router mounted elsewhere would be invisible to it,
# and the first route to ship without an auth test would be one nobody had
# decided to leave out.
from app.api.v1 import settings as settings_routes  # noqa: E402  (needs `router`)

router.include_router(settings_routes.router)

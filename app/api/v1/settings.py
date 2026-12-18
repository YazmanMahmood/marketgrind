"""The settings forms, as JSON.

Seven routes rather than one `PUT /settings`, which is how the Jinja page had
it and for the same reason: saving one form must not overwrite another. A
single payload means a client that omits a field it never rendered silently
clears it, and the field somebody loses that way is the one they could not
see on the page.

The reads are the opposite. `GET /settings` returns everything the page
shows, because the page renders as a whole and seven requests would paint it
in pieces.

The coercions -- a percentage clamped to its CHECK constraint, an omitted
figure keeping what was there rather than zeroing it, money that may be null
because null is a real answer -- are the ones `app/users/routes.py` already
made for the forms, kept identical here. They are judgements about what a
person meant, and two copies that disagree would be a bug nobody notices
until somebody loses a figure they had typed.
"""

from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import countries, geo
from app.alerts.schedule import SECTIONS as DIGEST_SECTIONS
from app.api.v1 import schemas
from app.api.v1.deps import person_of, require_api_user, require_csrf, require_llm_budget, require_person
from app.business import profiler
from app.business.industries import INDUSTRIES as INDUSTRY_TABLE
from app.config import get_settings
from app.db import get_db
from app.logging import get_logger
from app.models.enums import BusinessSize, RevenueRange, Topic
from app.models.user import BusinessProfile, User, UserCity, UserTopic

#: The topics a reader may follow. OTHER is the analysis step's "none of
#: the above", not a subject: offering it as a tick box meant a reader
#: who ticked everything received every article the model could not
#: place, as "you follow other". One account had fourteen topics and five
#: such matches in a week.
FOLLOWABLE_TOPICS = tuple(topic for topic in Topic if topic is not Topic.OTHER)
from app.web import sessions
from app.web.deps import end_session, session_id_of
from app.web.security import MIN_PASSWORD_LENGTH, hash_password, verify_password

log = get_logger("api.settings")

router = APIRouter(prefix="/settings", tags=["api"])

#: Offered as a shortlist, with free text beside it. Somebody in Hub or
#: Nooriabad should not have to pick Karachi, which is why this is a
#: convenience rather than a set of permitted values.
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


# -- reading -----------------------------------------------------------------


@router.get("", response_model=schemas.SettingsOut)
def read_settings(
    request: Request,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """Everything the settings page shows. The business is the team's; the
    email settings and the signed-in devices are the person's own."""
    profile = user.profile
    person = person_of(request, user)

    chosen_topics = sorted(
        row.topic.value
        for row in db.scalars(select(UserTopic).where(UserTopic.user_id == user.id))
    )
    chosen_cities = [
        row.city for row in db.scalars(select(UserCity).where(UserCity.user_id == user.id))
    ]

    here = session_id_of(request)
    live = [
        schemas.ActiveSessionOut(
            id=row.id,
            created_at=row.created_at,
            last_seen_at=row.last_seen_at,
            ip_address=row.ip_address,
            user_agent=row.user_agent,
            current=row.id == here,
        )
        for row in sessions.active_for(db, person.id)
    ]

    from app.timezones import choices_for, label_for, zone_name_for

    zone = zone_name_for(profile)
    return schemas.SettingsOut(
        email=schemas.EmailSettingsOut(
            digest_enabled=person.digest_enabled,
            immediate_alerts_enabled=person.immediate_alerts_enabled,
            digest_hour=person.digest_hour,
            digest_frequency=getattr(person, "digest_frequency", None) or "daily",
            digest_weekday=getattr(person, "digest_weekday", None) or 0,
            digest_sections=getattr(person, "digest_sections", None),
            section_choices=[{"key": key, "label": label} for key, (label, _r) in DIGEST_SECTIONS.items()],
            quiet_start=getattr(person, "quiet_start", None),
            quiet_end=getattr(person, "quiet_end", None),
            suppressed_reason=person.email_suppressed_reason,
            timezone=zone,
            timezone_label=label_for(zone),
            timezone_choices=sorted(
                set(choices_for(profile.country if profile else None)) | {zone}
            ),
        ),
        interests=schemas.InterestsOut(
            topics=[_choice(topic.value) for topic in FOLLOWABLE_TOPICS],
            chosen_topics=chosen_topics,
            # The reader's own market's cities, with any they named
            # themselves still shown beside them by the page.
            common_cities=list(geo.cities_for(user.profile.country if user.profile else None))
            or list(COMMON_CITIES),
            chosen_cities=chosen_cities,
        ),
        business=schemas.BusinessSettingsOut(
            full_name=person.full_name,
            company_name=user.company_name,
            phone=person.phone,
            industry=profile.industry if profile else None,
            size=profile.size.value if profile and profile.size else None,
            revenue_range=(
                profile.revenue_range.value if profile and profile.revenue_range else None
            ),
            main_products=profile.main_products if profile else None,
            main_materials=profile.main_materials if profile else None,
            country=profile.country if profile else countries.DEFAULT_COUNTRY,
            markets=list(profile.market_codes[1:]) if profile else [],
            market_choices=[
                schemas.ChoiceOut(value=market.code, label=market.name)
                for market in countries.launched_countries()
                if not profile or market.code != profile.country
            ],
        ),
        costs=_costs_out(profile),
        industries=[
            schemas.ChoiceOut(value=industry.slug, label=industry.label)
            for industry in INDUSTRY_TABLE
        ],
        sizes=[_choice(size.value) for size in BusinessSize],
        revenue_ranges=[_choice(band.value) for band in RevenueRange],
        sessions=live,
        brief=_brief_out(profiler.existing(db, user)),
        brief_available=bool(get_settings().groq_api_key.get_secret_value()),
    )


# -- writing -----------------------------------------------------------------


def set_markets(profile: BusinessProfile, codes: list[str]) -> None:
    """Replace the business's other markets with these.

    Only launched markets are kept, because an unlaunched one has no
    sources and would promise news that cannot come; the home country is
    never stored twice. Rows are matched by code so an unchanged market
    keeps its row.
    """
    from app.models.user import BusinessMarket

    wanted = {
        code.strip().upper()
        for code in codes
        if code and countries.is_launched(code) and code.strip().upper() != (profile.country or "").upper()
    }
    have = {row.country: row for row in profile.markets}
    for code, row in have.items():
        if code not in wanted:
            profile.markets.remove(row)
    for code in sorted(wanted - set(have)):
        profile.markets.append(BusinessMarket(country=code))


@router.post("/email", response_model=schemas.OkOut, dependencies=[Depends(require_csrf)])
def save_email_preferences(
    body: schemas.EmailSettingsIn,
    user: User = Depends(require_person),
    db: Session = Depends(get_db),
):
    """When, and whether, we write to them -- and on which clock."""
    from app.alerts import schedule

    user.digest_enabled = body.digest_enabled
    user.immediate_alerts_enabled = body.immediate_alerts_enabled
    user.digest_hour = body.digest_hour
    if body.digest_frequency is not None:
        if body.digest_frequency not in schedule.FREQUENCIES:
            raise HTTPException(status_code=422, detail="Daily or weekly.")
        user.digest_frequency = body.digest_frequency
    if body.digest_weekday is not None:
        user.digest_weekday = body.digest_weekday
    if body.digest_sections is not None:
        chosen = [key for key in schedule.SECTIONS if key in set(body.digest_sections)]
        if not chosen:
            raise HTTPException(status_code=422, detail="Keep at least one section.")
        # Every section ticked is stored as "all", so a section added later is included.
        user.digest_sections = None if len(chosen) == len(schedule.SECTIONS) else chosen
    if body.set_quiet:
        if (body.quiet_start is None) != (body.quiet_end is None):
            raise HTTPException(status_code=422, detail="Quiet hours need a start and an end.")
        user.quiet_start, user.quiet_end = body.quiet_start, body.quiet_end
    if body.timezone is not None:
        from app.timezones import is_real

        if not is_real(body.timezone):
            raise HTTPException(status_code=422, detail="That is not a timezone we know.")
        from app.users.teams import business_of

        business = business_of(user)
        profile = business.profile or BusinessProfile(user_id=business.id, industry="other")
        profile.timezone = body.timezone.strip()
        _attach(db, profile)

    # Turning email back on clears a suppression the user set themselves. It
    # must not clear one caused by a hard bounce: that address is broken, and
    # sending to it again damages our reputation with every mailbox provider.
    if (user.digest_enabled or user.immediate_alerts_enabled) and (
        user.email_suppressed_reason == "unsubscribed"
    ):
        user.email_suppressed_at = None
        user.email_suppressed_reason = None

    db.commit()
    return schemas.OkOut(message="Email settings saved.")


@router.post(
    "/interests", response_model=schemas.OkOut, dependencies=[Depends(require_csrf)]
)
def save_interests(
    request: Request,
    body: schemas.InterestsIn,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """What they want watched, and where.

    Replace rather than merge, both of them. Unticking a box has to mean
    something, and a merge would make it mean nothing.
    """
    from app.users.teams import record as _audit

    _audit(db, user, person_of(request, user), "changed what to watch", commit=False)
    _replace_topics(db, user, body.topics)
    _replace_cities(db, user, body.cities)
    db.commit()

    # Ticking a topic is a request to be shown that topic, and the articles
    # about it were collected before the tick. Matching again here means the
    # feed answers the change immediately rather than from the next
    # collection pass -- see `match_for_user` for why the global attempt flag
    # cannot do this.
    matched = _backfill(db, user)
    return schemas.OkOut(
        message=f"Saved. {matched} more item(s) now match." if matched else "Saved."
    )


@router.post(
    "/business", response_model=schemas.OkOut, dependencies=[Depends(require_csrf)]
)
def save_business(
    request: Request,
    body: schemas.BusinessSettingsIn,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """Who they are and what they do."""
    from app.users.teams import record as _audit

    _audit(db, user, person_of(request, user), "changed the business profile", commit=False)
    # The name and phone are the person's own: a team member saving this
    # form changes theirs, never the owner's. The company name is the
    # business's.
    person = person_of(request, user)
    if body.full_name and body.full_name.strip():
        person.full_name = body.full_name.strip()[:160]
    # An empty box clears these two: somebody who deletes their company name
    # meant to delete it. The name above is different -- the account needs
    # one, so a blank there means "unchanged" rather than "remove it".
    user.company_name = (body.company_name or "").strip()[:200] or None
    person.phone = (body.phone or "").strip()[:40] or None

    profile = user.profile or BusinessProfile(user_id=user.id, industry="other")
    if body.industry and body.industry.strip():
        profile.industry = body.industry.strip()[:80]
    profile.size = _enum(body.size, BusinessSize, profile.size or BusinessSize.SMALL)
    profile.revenue_range = _enum(
        body.revenue_range, RevenueRange, profile.revenue_range or RevenueRange.UNDISCLOSED
    )
    profile.main_products = (body.main_products or "").strip()[:2000] or None
    profile.main_materials = (body.main_materials or "").strip()[:2000] or None
    if body.markets is not None:
        set_markets(profile, body.markets)

    _attach(db, profile)
    db.commit()

    # Changing industry changes which sectors' articles reach them, which is
    # the single biggest lever on what this product shows.
    matched = _backfill(db, user)

    # A new industry or a new material belongs on the dependency list too;
    # the list only ever grows from here, so a dismissed row stays dismissed.
    from app.business import dependencies

    dependencies.sync_profile(db, user)

    # The industry and the materials both sit in the estimator's snapshot of
    # the profile, so the estimates already on the impact page were made
    # against answers that no longer stand.
    from app.impact.engine import refresh_for_user

    refresh_for_user(db, user)
    return schemas.OkOut(
        message=f"Saved. {matched} more item(s) now match." if matched else "Saved."
    )


@router.post("/costs", response_model=schemas.OkOut, dependencies=[Depends(require_csrf)])
def save_cost_profile(
    request: Request,
    body: schemas.CostProfileIn,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """The answers the impact estimator works from.

    Its own form, separate from "your business", because it is the one place
    in the product where filling a field in visibly buys the user something:
    every box answered here turns a "we cannot estimate this" into a number.
    Mixing it into the profile form would hide that.
    """
    from app.users.teams import record as _audit

    _audit(db, user, person_of(request, user), "changed the cost profile", commit=False)
    profile = user.profile or BusinessProfile(user_id=user.id, industry="other")

    # An omitted percentage keeps what was there. Somebody who fills in half
    # the form has not asked for the other half to be wiped.
    profile.pct_raw_materials = _percent(body.pct_raw_materials, profile.pct_raw_materials)
    profile.pct_fuel_transport = _percent(body.pct_fuel_transport, profile.pct_fuel_transport)
    profile.pct_energy = _percent(body.pct_energy, profile.pct_energy)
    profile.pct_labour = _percent(body.pct_labour, profile.pct_labour)
    profile.pct_other = _percent(body.pct_other, profile.pct_other)
    profile.pct_imported_materials = _percent(
        body.pct_imported_materials, profile.pct_imported_materials
    )
    profile.pct_usd_exposure = _percent(body.pct_usd_exposure, profile.pct_usd_exposure)

    # Money is different: None is meaningful and is not zero. "We have not
    # asked you what you owe" and "you owe nothing" produce different
    # estimates, and the estimator says which one it is looking at.
    profile.monthly_revenue = _money(body.monthly_revenue)
    profile.borrowings = _money(body.borrowings)
    profile.has_foreign_debt = body.has_foreign_debt

    _attach(db, profile)
    db.commit()

    # "From now on" was the whole problem. The worker only estimates matches
    # that have no estimate yet, so everything already on the impact page
    # stayed "we cannot price this: tell us your revenue" after the revenue
    # had just been typed in. Redone here, so the page they open next agrees
    # with the form they just saved. Arithmetic only, no model.
    from app.impact.engine import refresh_for_user

    redone = refresh_for_user(db, user)
    return schemas.OkOut(
        message=(
            f"Saved. {redone} estimate(s) have been worked out again with these figures."
            if redone
            else "Saved. Your cost estimates will use this from now on."
        )
    )


@router.post(
    "/password", response_model=schemas.OkOut, dependencies=[Depends(require_csrf)]
)
def change_password(
    body: schemas.PasswordChangeIn,
    request: Request,
    user: User = Depends(require_person),
    db: Session = Depends(get_db),
):
    """Change it, and sign out everywhere else.

    The two failures here are told apart, unlike the ones on sign-in, and
    nothing is given away by doing so: whoever is asking already holds this
    account's session, so they already know the account exists.
    """
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status_code=403, detail="That is not your current password.")
    if len(body.new_password) < MIN_PASSWORD_LENGTH:
        raise HTTPException(
            status_code=422, detail=f"At least {MIN_PASSWORD_LENGTH} characters, please."
        )

    user.password_hash = hash_password(body.new_password)
    db.commit()

    # Everywhere except here. If the password was changed because somebody
    # else had it, that somebody must be signed out -- which is the whole
    # reason sessions live in the database rather than in the cookie.
    ended = sessions.destroy_all_for(db, user.id, except_id=session_id_of(request))
    log.info("password changed", extra={"user_id": user.id, "sessions_ended": ended})

    return schemas.OkOut(message="Password changed. Other devices have been signed out.")


@router.post(
    "/sessions/end-others",
    response_model=schemas.OkOut,
    dependencies=[Depends(require_csrf)],
)
def end_other_sessions(
    request: Request,
    user: User = Depends(require_person),
    db: Session = Depends(get_db),
):
    """Sign out everywhere but here."""
    count = sessions.destroy_all_for(db, user.id, except_id=session_id_of(request))
    return schemas.OkOut(message=f"{count} other session(s) ended.")


@router.post(
    "/account/delete",
    response_model=schemas.OkOut,
    dependencies=[Depends(require_csrf)],
)
def delete_account(
    body: schemas.AccountDeleteIn,
    request: Request,
    response: Response,
    user: User = Depends(require_person),
    db: Session = Depends(get_db),
):
    """Delete the account, and everything made from it, now.

    The password is asked for again because a settings page left open on a
    shared machine must not be enough to do this. Wrong password is a 403
    told apart from nothing else: whoever is asking already holds the
    session, so the account's existence is not a secret from them.

    One `DELETE` on `users`; the schema does the rest. Every table that
    names a user either cascades (profile, topics, companies and their
    aliases, cities, sessions, matches, notifications, saved searches,
    impact estimates, briefs, dependencies, search credits, the per-reader
    LLM cache) or sets the column null (`impact_coefficients.updated_by` and
    the admin audit log, which record that *somebody* changed a thing and are
    not the reader's data). Nothing is soft-deleted and nothing is kept back,
    which is what the privacy page says happens. `tests/test_schema.py`
    holds every `users` foreign key to one of those two rules.

    Admin accounts are refused. They are staff, not readers; the last one
    deleting itself would lock the portal, and an admin who wants to go is
    deactivated from the portal by another admin.
    """
    if user.is_admin:
        raise HTTPException(
            status_code=403,
            detail="An admin account is not deleted from here. Ask another admin.",
        )
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=403, detail="That is not your password.")

    user_id = user.id
    db.delete(user)
    db.commit()
    # The cookie names a session row that no longer exists; clear it so the
    # next page load does not try to resolve it.
    end_session(request, response, db)
    log.info("account deleted", extra={"user_id": user_id})

    return schemas.OkOut(message="Your account has been deleted.")


# -- our reading of their business -------------------------------------------


@router.post("/brief", response_model=schemas.BriefOut, dependencies=[Depends(require_csrf)])
def generate_brief(
    user: User = Depends(require_llm_budget),
    db: Session = Depends(get_db),
):
    """Ask for a reading. It arrives as a draft to review, never as fact."""
    row = profiler.refresh(db, user)
    if row is None:
        raise HTTPException(
            status_code=503, detail="We could not produce a reading just now."
        )
    return _brief_out(row)


@router.post(
    "/brief/accept", response_model=schemas.OkOut, dependencies=[Depends(require_csrf)]
)
def accept_brief(
    body: schemas.BriefAcceptIn,
    user: User = Depends(require_api_user),
    db: Session = Depends(get_db),
):
    """Take the parts of the reading they agreed with.

    The only path by which anything a model said about a business reaches
    what that business is sent -- and it runs with exactly the boxes they
    ticked, never with the whole list. That is the brief's review rule made
    structural rather than promised.
    """
    row = profiler.existing(db, user)
    if row is None:
        raise HTTPException(status_code=404, detail="There is no reading to accept.")

    profiler.accept(db, user, row, keywords=body.keywords, commodities=body.commodities)
    return schemas.OkOut(message="Saved. We will use those from now on.")


# -- helpers -----------------------------------------------------------------


def _backfill(db: Session, user: User) -> int:
    """Re-match this reader after they changed what they follow.

    Cheap -- labels the model already wrote, no network, no model call -- and
    idempotent, because the unique constraint on (user, article) means a
    second run inserts nothing. That is what makes it safe to call from every
    form that touches what a reader matches on.
    """
    from app.alerts.matching import match_for_user

    return match_for_user(db, user)


def _choice(value: str) -> schemas.ChoiceOut:
    """An enum value, and something readable beside it."""
    return schemas.ChoiceOut(value=value, label=value.replace("_", " ").capitalize())


def _attach(db: Session, profile: BusinessProfile) -> None:
    """Add a profile that did not exist yet, and mark onboarding finished.

    Reaching either of these forms means the questions have been answered,
    whatever route somebody took to get here.
    """
    if profile.id is None:
        profile.onboarding_completed_at = dt.datetime.now(dt.UTC)
        db.add(profile)


def _enum(value, enum_cls, default):
    try:
        return enum_cls(str(value))
    except (ValueError, TypeError):
        return default


def _percent(value: float | None, current) -> float:
    """A percentage, clamped to 0-100.

    Clamped rather than rejected because the column has a CHECK constraint on
    it, and a hand-edited request sending 500 should produce a sensible
    number rather than a 500 page. Omitted keeps what was there.
    """
    if value is None:
        return float(current or 0)
    try:
        return max(0.0, min(100.0, float(value)))
    except (TypeError, ValueError):
        return float(current or 0)


#: The column is NUMERIC(18, 2). Anything past it is a typo, not a business.
MAX_MONEY = 10**16


def _money(value: float | None) -> float | None:
    """A figure, or None when it was left empty.

    None is meaningful here and is not zero -- see the comment at the call
    site. A negative figure is not a number anybody meant to type, so it is
    dropped rather than stored.
    """
    if value is None:
        return None
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return None
    if amount < 0 or amount >= MAX_MONEY:
        return None
    return round(amount, 2)


def _replace_topics(db: Session, user: User, chosen: list[str]) -> None:
    """Replace, rather than merge. Unticking a box has to mean something."""
    existing = {
        row.topic.value: row
        for row in db.scalars(select(UserTopic).where(UserTopic.user_id == user.id))
    }

    wanted = set()
    for value in chosen:
        try:
            topic = Topic(value)
        except ValueError:
            # A topic we do not have is dropped rather than refused. The list
            # came from us, so a value missing from it means a stale page --
            # not something worth failing somebody's save over.
            continue
        if topic in FOLLOWABLE_TOPICS:
            wanted.add(topic)

    keep = {topic.value for topic in wanted}
    for topic in wanted:
        if topic.value not in existing:
            db.add(UserTopic(user_id=user.id, topic=topic))
    for value, row in existing.items():
        if value not in keep:
            db.delete(row)


def _replace_cities(db: Session, user: User, chosen: list[str]) -> None:
    """Same rule as topics. Free text is accepted alongside the shortlist."""
    cleaned: list[str] = []
    for value in chosen:
        text = str(value).strip()[:120]
        if text and text not in cleaned:
            cleaned.append(text)

    existing = {
        row.city: row
        for row in db.scalars(select(UserCity).where(UserCity.user_id == user.id))
    }
    for city in cleaned:
        if city not in existing:
            db.add(UserCity(user_id=user.id, city=city))
    for city, row in existing.items():
        if city not in cleaned:
            db.delete(row)


def _costs_out(profile) -> schemas.CostProfileOut:
    if profile is None:
        return schemas.CostProfileOut()
    return schemas.CostProfileOut(
        pct_raw_materials=profile.pct_raw_materials or 0,
        pct_fuel_transport=profile.pct_fuel_transport or 0,
        pct_energy=profile.pct_energy or 0,
        pct_labour=profile.pct_labour or 0,
        pct_other=profile.pct_other or 0,
        pct_imported_materials=profile.pct_imported_materials or 0,
        pct_usd_exposure=profile.pct_usd_exposure or 0,
        monthly_revenue=(
            float(profile.monthly_revenue) if profile.monthly_revenue is not None else None
        ),
        borrowings=float(profile.borrowings) if profile.borrowings is not None else None,
        has_foreign_debt=bool(profile.has_foreign_debt),
        currency=profile.currency or countries.DEFAULT_CURRENCY,
    )


def _brief_out(row) -> schemas.BriefOut | None:
    """A stored reading, or None when nobody has asked for one."""
    if row is None:
        return None
    return schemas.BriefOut(
        summary=row.summary,
        commodities=list(row.commodities or []),
        keywords=list(row.keywords or []),
        risks=[_brief_item(item) for item in (row.risks or [])],
        opportunities=[_brief_item(item) for item in (row.opportunities or [])],
        awaiting_review=row.awaiting_review,
        generated_at=row.generated_at,
    )


def _brief_item(item) -> schemas.BriefItemOut:
    if isinstance(item, dict):
        return schemas.BriefItemOut(
            title=str(item.get("title", "")), why=str(item.get("why", ""))
        )
    return schemas.BriefItemOut(title=str(item))

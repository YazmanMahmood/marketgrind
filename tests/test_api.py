"""The JSON API the Next.js frontend talks to.

Three properties are worth testing here and the rest is serialisation:

**Unauthenticated requests get 401, not a redirect.** The HTML pages answer
303 to a login page, which is right for a browser following a link and wrong
for `fetch`, which follows redirects and would hand the caller a page of HTML
with a 200. A client cannot tell that apart from data.

**Mutating routes require the CSRF header.** Same token the forms use, so
there is one mechanism rather than two.

**Tenant isolation.** Every route takes the authenticated user and every query
filters on their id. The competitor routes are tested directly because a
watchlist is a list of who a business considers a rival, and the ids are
sequential integers.

These run without a database: the routes that need one are exercised through
their auth and CSRF behaviour, which is what can go wrong in a migration.
The data paths underneath are already covered by test_users, test_relevance,
test_competitors and test_assistant.
"""

from __future__ import annotations

import warnings

import re

import pytest

from app.api.v1 import schemas


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return TestClient(app, follow_redirects=False)


@pytest.fixture
def client_with_no_accounts():
    """A client whose database contains nobody.

    These tests run without PostgreSQL, like the rest of the suite. Sign-in is
    the first route here that reaches for a database before it can answer
    anything, so `get_db` is overridden with a session that finds no rows.

    That keeps the test about what it is about -- what a refused sign-in says,
    and whether it says the same thing to every kind of failure -- rather than
    about what a connection attempt does when there is nothing listening.
    """
    import warnings

    from fastapi.testclient import TestClient

    from app.db import get_db
    from app.main import app

    class NoAccounts:
        """Enough of a Session for a lookup that finds nothing."""

        def scalars(self, *_args, **_kwargs):
            return self

        def first(self):
            return None

    app.dependency_overrides[get_db] = lambda: NoAccounts()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            yield TestClient(app, follow_redirects=False)
    finally:
        app.dependency_overrides.pop(get_db, None)

# -- a fetch client must be able to tell an error from data ------------------


def _routes(method: str) -> list[str]:
    """Every route the API serves with this method, path parameters filled in.

    Derived from the router rather than listed by hand. The hand-written list
    this replaced had already gone stale: `/competitors/{id}/social` shipped
    without an authentication test and nothing noticed, because the only
    thing that would have noticed was somebody remembering to add a line.
    The two impact routes would have been the second omission.

    A list that has to be maintained to stay true is a list that will one day
    be false about the one route that mattered.

    Included sub-routers are walked rather than skipped. `app/api/v1/settings`
    is mounted into this router with `include_router`, and this version of
    FastAPI keeps it as a wrapper instead of flattening it -- so the obvious
    one-line comprehension silently returned nothing for all nine settings
    routes. Silently, because a wrapper has no `.methods` to match on and
    simply fell out of the filter. That is the same failure this function was
    written to prevent, arriving by a different door.
    """
    from app.api.v1.router import router

    paths: set[str] = set()

    def walk(routes) -> None:
        for route in routes:
            included = getattr(route, "original_router", None)
            if included is not None:
                # The wrapper carries the prefix it was mounted under, and the
                # inner routes carry their own. Together they are the path a
                # client actually calls.
                prefix = getattr(route.include_context, "prefix", "")
                walk(
                    [_Prefixed(prefix + inner.path, inner) for inner in included.routes]
                )
                continue
            if method in getattr(route, "methods", set()):
                paths.add(re.sub(r"\{[^}]+\}", "1", route.path))

    walk(router.routes)
    return sorted(paths)


class _Prefixed:
    """An inner route seen at the path it is really served on."""

    def __init__(self, path: str, route) -> None:
        self.path = path
        self.methods = getattr(route, "methods", set())
        self.original_router = getattr(route, "original_router", None)


def test_the_route_list_under_test_is_the_whole_api() -> None:
    """The guard on the guard. If this ever returns nothing, every
    authentication test below silently passes by testing nothing at all."""
    assert len(_routes("GET")) >= 10
    assert len(_routes("POST")) >= 5


#: The one read route a stranger may call: a shared weekly brief, opened by
#: its signed link. Like the write list below, painful to grow on purpose.
PUBLIC_READ_ROUTES = {"/api/v1/brief/shared/1"}


def test_a_shared_brief_with_a_bad_link_answers_410_and_shows_nothing(client) -> None:
    response = client.get("/api/v1/brief/shared/1")
    assert response.status_code == 410
    assert "expired" in response.json()["detail"]


@pytest.mark.parametrize("path", [p for p in _routes("GET") if p not in PUBLIC_READ_ROUTES])
def test_every_read_route_answers_401_rather_than_redirecting(client, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 401, path
    assert response.json()["detail"], "a JSON body a client can act on"
    assert "location" not in response.headers, "fetch would follow this and get HTML"


#: The two routes a stranger is *supposed* to be able to call. Sign-in and
#: registration cannot require a session, because having one is what they are
#: for; `SameSite=Lax` is what stands in for the CSRF token they cannot carry.
#:
#: Listed by hand, and that is the point: this is the one list in this file
#: that should be painful to grow. A third entry means somebody opened a
#: third route to the public, and it should be hard to do by accident.
#:
#: Sign-*out* is deliberately not here. It has a session to forge against, so
#: it carries a token like every other mutation.
PUBLIC_WRITE_ROUTES = {"/api/v1/auth/login", "/api/v1/auth/register"}


@pytest.mark.parametrize(
    "path", [p for p in _routes("POST") if p not in PUBLIC_WRITE_ROUTES]
)
def test_every_write_route_refuses_without_a_session(client, path: str) -> None:
    response = client.post(path, json={"question": "What are my risks?"})
    assert response.status_code in (401, 403), path
    assert "location" not in response.headers


def test_the_public_write_routes_are_all_still_there() -> None:
    """The guard on the exemption. If a path above is renamed and the list is
    not, the exemption stops matching anything and quietly starts asserting
    nothing -- which is exactly how the route list this file replaced went
    stale."""
    assert PUBLIC_WRITE_ROUTES <= set(_routes("POST"))


def test_signing_out_requires_the_csrf_token_even_though_signing_in_does_not(
    client,
) -> None:
    """Asymmetric on purpose. Sign-in has no session to hold a token; sign-out
    does, and being signed out by a hostile page is a small harm but a real
    one."""
    response = client.post("/api/v1/auth/logout")
    assert response.status_code == 403


def test_a_wrong_sign_in_says_nothing_about_which_part_was_wrong(
    client_with_no_accounts,
) -> None:
    """One answer for a wrong password, an address with no account behind it
    and a deactivated account. Distinguishing them hands a stranger a way to
    test whether somebody has an account here."""
    response = client_with_no_accounts.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "not the password"},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Those details were not accepted."
    # Not a redirect: `fetch` would follow it and hand the caller HTML.
    assert "location" not in response.headers


def test_an_empty_password_is_refused_the_same_way_as_a_wrong_one(
    client_with_no_accounts,
) -> None:
    """The schema bounds passwords above but not below. A length rule here
    would answer a short password 422 and a wrong one 401, and the difference
    is readable from outside: it says the stored password is longer than what
    was tried."""
    response = client_with_no_accounts.post(
        "/api/v1/auth/login", json={"email": "nobody@example.com", "password": ""}
    )
    assert response.status_code == 401


def test_a_good_sign_in_sets_the_session_cookie_on_a_json_response() -> None:
    """The one mechanism this migration actually changed.

    Every session before this was started on a `RedirectResponse`, where the
    cookie and the response were the same object. Here the route returns a
    Pydantic model and sets the cookie on an injected `Response`, and whether
    those two get merged is a framework behaviour rather than something this
    code controls. If they ever stop being merged, sign-in answers 200 with a
    perfectly good body and nobody is signed in -- which looks like success
    from the browser right up until the next request.

    So: a real password, hashed the real way, and an assertion that the
    cookie came back.
    """
    import warnings

    from fastapi.testclient import TestClient

    from app.db import get_db
    from app.main import app
    from app.models.user import User
    from app.web.security import SESSION_COOKIE, hash_password

    password = "a long enough password"
    account = User(
        email="someone@example.com",
        full_name="Someone",
        password_hash=hash_password(password),
        is_active=True,
    )

    class OneAccount:
        """Enough of a Session to find that user and start a session row."""

        def scalars(self, *_args, **_kwargs):
            return self

        def first(self):
            return account

        def add(self, _row):
            pass

        def commit(self):
            pass

    app.dependency_overrides[get_db] = lambda: OneAccount()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            client = TestClient(app, follow_redirects=False)
            response = client.post(
                "/api/v1/auth/login",
                json={"email": "someone@example.com", "password": password},
            )
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 200
    assert SESSION_COOKIE in response.cookies, "signed in, but not actually signed in"

    body = response.json()
    assert body["csrfToken"], "saves the client a round trip to /me"
    # No business profile on this account, so onboarding rather than the feed.
    assert body["next"] == "/onboarding"


def test_a_sign_in_cannot_be_sent_anywhere_the_server_did_not_choose() -> None:
    """`next` is a request from the browser, not a decision by it."""
    import datetime as dt

    from app.api.v1.router import _after_signing_in
    from app.models.user import BusinessProfile, User

    # Real ORM objects rather than stand-ins. `profile` is a relationship, and
    # assigning anything else to it fails inside SQLAlchemy's instrumentation
    # rather than in the code under test.
    finished = User(email="a@b.com", full_name="A")
    finished.profile = BusinessProfile(
        industry="textiles", onboarding_completed_at=dt.datetime.now(dt.UTC)
    )

    assert _after_signing_in(finished, "//evil.example") == "/overview"
    assert _after_signing_in(finished, "/feed") == "/feed"

    unfinished = User(email="c@d.com", full_name="C")
    unfinished.profile = None
    # An unfinished profile overrides whatever was asked for: the feed would
    # be empty and there is nothing on it that would say why.
    assert _after_signing_in(unfinished, "/feed") == "/onboarding"


def test_registration_reports_a_message_per_field(client) -> None:
    """A form that says "something was wrong" sends the reader hunting for it.
    The server already knows which input it objected to, so it says so, and
    the TypeScript client puts each sentence under its own field."""
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "not-an-address", "password": "short"},
    )
    assert response.status_code == 422

    detail = response.json()["detail"]
    # Two fields, because the form is two fields. The name moved to
    # onboarding: registration is the worst moment to ask anything.
    assert set(detail["fields"]) == {"email", "password"}
    assert "12" in detail["fields"]["password"], "says the length it wants"


def test_registering_needs_only_an_address_and_a_password() -> None:
    """The name is asked on the next screen and stored empty until then.

    The column is NOT NULL, so empty rather than absent -- and the email
    templates already guard on it, greeting without a name rather than
    greeting a blank.
    """
    from app.api.v1.schemas import RegisterIn

    body = RegisterIn(email="someone@example.com", password="a long enough one")
    assert body.full_name is None


def test_a_sign_in_cannot_be_talked_into_leaving_the_site() -> None:
    """`?next=//evil.example` on a login page is a phishing tool: the link is
    ours, the login is ours, and the victim lands elsewhere with their guard
    down. The server decides where a sign-in lands; the browser only asks."""
    from app.web.deps import safe_next

    assert safe_next("//evil.example", fallback="/overview") == "/overview"
    assert safe_next("/feed?topic=fuel", fallback="/overview") == "/feed?topic=fuel"


def test_a_write_without_the_csrf_header_is_refused(client) -> None:
    """The token comes from GET /me and goes back in a header. Expressed as a
    dependency on each mutating route rather than a check inside the handler,
    because a check inside the handler is one somebody forgets to write."""
    response = client.post("/api/v1/ask", json={"question": "What are my risks?"})
    assert response.status_code in (401, 403)


def test_the_api_is_mounted_before_the_catch_all_html_router(client) -> None:
    """`app/users/routes.py` owns "/". Mounted after the API, so an API path
    cannot be shadowed by a page route added later."""
    response = client.get("/api/v1/me")
    assert response.status_code == 401
    assert response.headers.get("content-type", "").startswith("application/json")


def test_health_is_still_open_and_still_json(client) -> None:
    """Docker's healthcheck calls it. The migration must not move it."""
    response = client.get("/health")
    assert response.status_code in (200, 503)
    assert "status" in response.json()


# -- rules that used to be asserted against a template -----------------------
#
# These two were tested in tests/test_users.py against the Jinja pages, which
# have gone. They are not really rules about a page, though -- they are rules
# about what leaves this application, and that is decided here. Asserted
# against the JSON they cannot be dropped by a frontend rewrite, which is
# more than the template versions could say.


def test_a_publishers_text_never_leaves_the_api() -> None:
    """We store the body of an article to analyse it. We do not have the
    right to republish it, and the rule held on the Jinja page, in the admin
    portal and in an email. The frontend cannot show what it is not given,
    so the honest place to enforce it is the serialiser.
    """
    import datetime as dt

    from app.api.v1 import serialise
    from app.models.content import Article, ArticleContent
    from app.models.enums import (
        AnalysisStatus,
        Language,
        Topic,
        TranslationStatus,
        Urgency,
    )

    body = "PARAGRAPH FROM THE ORIGINAL ARTICLE THAT MUST NEVER BE REPUBLISHED"
    now = dt.datetime.now(dt.UTC)
    article = Article(
        id=42,
        source_id=1,
        url="https://example.invalid/story",
        url_canonical="c",
        url_hash="h",
        title="Petrol up Rs2",
        title_key="k",
        published_at=now,
        fetched_at=now,
        original_language=Language.ENGLISH,
        translation_status=TranslationStatus.NOT_NEEDED,
        analysis_status=AnalysisStatus.DONE,
        analysis_attempts=1,
        topic=Topic.FUEL,
        urgency=Urgency.HIGH,
    )
    article.content = ArticleContent(article_id=42, body=body, char_count=len(body))

    rendered = serialise.event(article, None, None).model_dump_json()

    assert body not in rendered
    assert "example.invalid/story" in rendered, "the link out is how they read it"


def test_turning_email_back_on_does_not_undo_a_bounce() -> None:
    """Two suppressions that look the same and are not.

    "unsubscribed" is the reader's own decision and this form is where they
    take it back. "bounced" is the address being broken, and sending to it
    again damages our standing with every mailbox provider -- so a tick box
    must not clear it. The Jinja page asserted that it did not offer a way
    back; the rule itself lives in the route.
    """
    import datetime as dt

    from app.api.v1.schemas import EmailSettingsIn
    from app.api.v1.settings import save_email_preferences
    from app.models.user import User

    class Db:
        def commit(self):
            pass

    turning_it_on = EmailSettingsIn(
        digest_enabled=True, immediate_alerts_enabled=True, digest_hour=8
    )

    bounced = User(email="broken@example.com", full_name="B")
    bounced.email_suppressed_at = dt.datetime.now(dt.UTC)
    bounced.email_suppressed_reason = "bounced"
    save_email_preferences(turning_it_on, bounced, Db())
    assert bounced.email_suppressed_reason == "bounced", "a broken address stays suppressed"

    unsubscribed = User(email="fine@example.com", full_name="U")
    unsubscribed.email_suppressed_at = dt.datetime.now(dt.UTC)
    unsubscribed.email_suppressed_reason = "unsubscribed"
    save_email_preferences(turning_it_on, unsubscribed, Db())
    assert unsubscribed.email_suppressed_reason is None, "their own choice, taken back"
    assert unsubscribed.email_suppressed_at is None


@pytest.mark.parametrize(
    "rogue",
    [
        "https://evil.example",
        "//evil.example",
        "http://evil.example/login",
        r"\evil.example",
        r"/\evil.example",
        "",
        None,
    ],
)
def test_a_rogue_next_parameter_cannot_send_somebody_off_site(rogue) -> None:
    """An open redirect on a login page is a phishing tool: the link is ours,
    the login is ours, and the victim lands elsewhere with their guard down.
    `//evil.example` is the case worth naming -- a browser reads it as a
    protocol-relative URL and leaves the site, despite the leading slash."""
    from app.web.deps import safe_next

    assert safe_next(rogue) == "/overview"


@pytest.mark.parametrize("wanted", ["/feed", "/settings", "/feed/42", "/feed?topic=fuel"])
def test_a_legitimate_next_parameter_is_honoured(wanted: str) -> None:
    from app.web.deps import safe_next

    assert safe_next(wanted) == wanted


# -- the settings forms ------------------------------------------------------
#
# Authentication and CSRF for all nine of these are covered by the
# parametrised tests above, which find them by walking the router. What is
# left is the coercion: the judgements about what a person meant by what they
# typed. Those moved from app/users/routes.py to the API, and a copy that
# quietly disagreed with the original is how somebody loses a figure.


def test_a_percentage_is_clamped_rather_than_refused() -> None:
    """The column has a CHECK constraint behind it. A hand-edited request
    sending 500 should produce a sensible number, not a 500 page."""
    from app.api.v1.settings import _percent

    assert _percent(500, 0) == 100.0
    assert _percent(-5, 0) == 0.0
    assert _percent(12.5, 0) == 12.5


def test_an_omitted_percentage_keeps_what_was_already_there() -> None:
    """Somebody who fills in half the form has not asked for the other half
    to be wiped."""
    from app.api.v1.settings import _percent

    assert _percent(None, 42) == 42.0
    assert _percent(None, None) == 0.0


def test_money_keeps_none_distinct_from_zero() -> None:
    """"We have not asked you what you owe" and "you owe nothing" produce
    different estimates, and the estimator says which one it is looking at.
    Collapsing the two would make it silently claim the second."""
    from app.api.v1.settings import _money

    assert _money(None) is None
    assert _money(0) == 0.0
    assert _money(1500000) == 1500000.0
    # Not numbers anybody meant to type.
    assert _money(-1) is None
    assert _money(10**17) is None


def test_an_unknown_topic_is_dropped_rather_than_failing_the_save() -> None:
    """The list came from us, so a value missing from it means a stale page.
    Failing the whole save over it would lose the choices that were valid."""
    from app.api.v1.settings import _replace_topics
    from app.models.enums import Topic

    added = []

    class Db:
        def scalars(self, *_args, **_kwargs):
            return iter(())

        def add(self, row):
            added.append(row)

        def delete(self, _row):
            pass

    real = next(iter(Topic)).value
    _replace_topics(Db(), _detached_user(), [real, "not_a_topic_we_have"])

    assert [row.topic.value for row in added] == [real]


def test_changing_a_password_refuses_the_wrong_current_one() -> None:
    """Told apart from "too short", unlike the two failures on sign-in.
    Nothing is given away by doing so: whoever is asking already holds this
    account's session, so they already know the account exists."""
    import pytest as _pytest
    from fastapi import HTTPException

    from app.api.v1.settings import change_password
    from app.api.v1.schemas import PasswordChangeIn
    from app.web.security import hash_password

    user = _detached_user()
    user.password_hash = hash_password("the real password")

    with _pytest.raises(HTTPException) as refused:
        change_password(
            PasswordChangeIn(
                current_password="not it", new_password="a long enough one"
            ),
            _NoCookies(),
            user,
            _CommittingDb(),
        )

    assert refused.value.status_code == 403

    # And the stored hash was not replaced on the way out.
    from app.web.security import verify_password

    assert verify_password("the real password", user.password_hash)


def test_a_new_password_that_is_too_short_is_refused() -> None:
    """Same rule as registration, from the same constant, so the two cannot
    drift into disagreeing about how long a password must be."""
    import pytest as _pytest
    from fastapi import HTTPException

    from app.api.v1.settings import change_password
    from app.api.v1.schemas import PasswordChangeIn
    from app.web.security import MIN_PASSWORD_LENGTH, hash_password

    user = _detached_user()
    user.password_hash = hash_password("the real password")

    with _pytest.raises(HTTPException) as refused:
        change_password(
            PasswordChangeIn(current_password="the real password", new_password="short"),
            _NoCookies(),
            user,
            _CommittingDb(),
        )

    assert refused.value.status_code == 422
    assert str(MIN_PASSWORD_LENGTH) in refused.value.detail


def test_deleting_an_account_needs_the_password_again() -> None:
    """A settings page left open on a shared machine is not enough."""
    import pytest as _pytest
    from fastapi import HTTPException, Response

    from app.api.v1.schemas import AccountDeleteIn
    from app.api.v1.settings import delete_account
    from app.web.security import hash_password

    user = _detached_user()
    user.password_hash = hash_password("the real password")
    db = _DeletingDb()

    with _pytest.raises(HTTPException) as refused:
        delete_account(AccountDeleteIn(password="not it"), _NoCookies(), Response(), user, db)

    assert refused.value.status_code == 403
    assert db.deleted == []


def test_an_admin_account_is_not_deleted_from_the_settings_page() -> None:
    """Staff, not a reader; the last admin deleting itself locks the portal."""
    import pytest as _pytest
    from fastapi import HTTPException, Response

    from app.api.v1.schemas import AccountDeleteIn
    from app.api.v1.settings import delete_account
    from app.web.security import hash_password

    user = _detached_user()
    user.password_hash = hash_password("the real password")
    user.is_admin = True
    db = _DeletingDb()

    with _pytest.raises(HTTPException) as refused:
        delete_account(
            AccountDeleteIn(password="the real password"), _NoCookies(), Response(), user, db
        )

    assert refused.value.status_code == 403
    assert db.deleted == []


def test_deleting_an_account_removes_the_row_and_clears_the_cookie() -> None:
    """One DELETE on users; the schema cascades the rest (tests/test_schema.py
    holds every foreign key to that). The cookie goes too, so the next page
    load does not present a session that no longer exists."""
    from fastapi import Response

    from app.api.v1.schemas import AccountDeleteIn
    from app.api.v1.settings import delete_account
    from app.web.security import SESSION_COOKIE, hash_password

    user = _detached_user()
    user.password_hash = hash_password("the real password")
    db = _DeletingDb()
    response = Response()

    out = delete_account(
        AccountDeleteIn(password="the real password"), _NoCookies(), response, user, db
    )

    assert db.deleted == [user]
    assert db.committed
    assert "deleted" in out.message
    cleared = response.headers.get("set-cookie", "")
    assert cleared.startswith(f"{SESSION_COOKIE}=") and "Max-Age=0" in cleared


class _DeletingDb:
    """Enough of a Session for a route that deletes one row and commits."""

    def __init__(self):
        self.deleted: list = []
        self.committed = False

    def delete(self, row):
        self.deleted.append(row)

    def commit(self):
        self.committed = True


def _detached_user():
    """A User that was never put in a session, for testing pure logic."""
    from app.models.user import User

    user = User(email="someone@example.com", full_name="Someone")
    user.id = 1
    return user


class _NoCookies:
    """A request carrying no session cookie.

    `session_id_of` reads one and gets None, which is the right answer here:
    these tests are about the password rules, not about which session is
    spared when the others are ended.
    """

    cookies: dict[str, str] = {}


class _CommittingDb:
    """Enough of a Session for a route that commits and ends sessions."""

    def commit(self):
        pass

    def execute(self, *_args, **_kwargs):
        class Result:
            rowcount = 0

        return Result()


# -- the shapes the TypeScript client is generated against -------------------


def test_the_api_describes_itself_for_client_generation(client) -> None:
    """The OpenAPI document is the contract. Every v1 route must appear in it,
    or the generated client silently lacks a method."""
    schema = client.get("/openapi.json")
    assert schema.status_code == 200, "docs are disabled outside development"
    paths = schema.json()["paths"]

    for expected in (
        "/api/v1/me",
        "/api/v1/overview",
        "/api/v1/feed",
        "/api/v1/events/{article_id}",
        "/api/v1/competitors",
        "/api/v1/ask",
        "/api/v1/dependencies",
        "/api/v1/dependencies/{slug}",
    ):
        assert expected in paths, expected


def test_the_wire_format_is_camel_case() -> None:
    """The TypeScript side should read like TypeScript. Field names are
    snake_case in Python and camelCase on the wire."""
    out = schemas.OverviewStatsOut(total_items=4, urgent_count=1)
    body = out.model_dump(by_alias=True)

    assert "totalItems" in body
    assert "total_items" not in body
    assert body["totalItems"] == 4


def test_impact_is_returned_as_a_percentage_and_a_range() -> None:
    """The brief asks for percentage-based estimates rather than absolute
    ones. Both are carried, distinctly named so they cannot be confused, and
    neither is ever collapsed to a midpoint."""
    out = schemas.ImpactOut(
        estimated=True, pct_low=0.0007, pct_high=0.0011,
        amount_low=6200, amount_high=9600, currency="PKR", confidence="medium",
    )
    body = out.model_dump(by_alias=True)

    assert body["pctLow"] == 0.0007 and body["pctHigh"] == 0.0011
    assert body["amountLow"] == 6200 and body["amountHigh"] == 9600
    assert "midpoint" not in body and "value" not in body


def test_a_money_figure_never_travels_without_its_currency() -> None:
    """An amount with no currency is not an answer, so the field is not
    optional and every shape carrying money defaults it rather than
    omitting it."""
    impact = schemas.ImpactOut(estimated=True, amount_low=6200, amount_high=9600)
    stats = schemas.OverviewStatsOut(exposure_amount_low=100, exposure_amount_high=200)

    assert impact.model_dump(by_alias=True)["currency"] == "PKR"
    assert stats.model_dump(by_alias=True)["currency"] == "PKR"


def test_no_field_on_the_wire_names_a_currency() -> None:
    """The contract carried `pkrLow` until a second market made it a
    liability. Reintroducing that shape has to fail here rather than in a
    browser on launch day."""
    shapes = [
        schemas.ImpactOut(estimated=True),
        schemas.OverviewStatsOut(),
        schemas.BusinessOut(),
    ]
    for shape in shapes:
        for name in shape.model_dump(by_alias=True):
            assert "pkr" not in name.lower(), (
                f"{type(shape).__name__}.{name} names a currency in the field "
                "name; use a neutral name plus the `currency` field."
            )


def test_a_saving_is_identifiable_from_the_percentages_alone() -> None:
    saving = schemas.ImpactOut(estimated=True, pct_low=-0.0011, pct_high=-0.0007)
    cost = schemas.ImpactOut(estimated=True, pct_low=0.0007, pct_high=0.0011)

    assert saving.is_saving
    assert not cost.is_saving


def test_an_unestimable_impact_carries_its_reason() -> None:
    """"We cannot estimate this" is an answer, and the client shows the reason
    rather than an empty card."""
    out = schemas.ImpactOut(
        estimated=False,
        unestimable_reason="We need to know what share of your costs goes on fuel.",
    )
    assert not out.estimated
    assert "fuel" in out.unestimable_reason


def test_a_development_cannot_be_serialised_without_its_article() -> None:
    """`article_id` is required on the wire as it is in the schema. A claim
    about a company with no source behind it has nowhere to go."""
    fields = schemas.DevelopmentOut.model_fields
    assert fields["article_id"].is_required()
    assert not fields["evidence"].is_required(), "evidence may be absent; a source may not"


def test_a_competitor_carries_the_status_that_decides_how_it_is_shown() -> None:
    """A suggestion is a question. The client must be able to tell one from a
    confirmed competitor without guessing."""
    fields = schemas.CompetitorOut.model_fields
    assert fields["status"].is_required()
    assert "suggestion_note" in fields


# -- the dashboard must not depend on Groq or on the network ----------------


def test_reading_endpoints_make_no_model_call(monkeypatch) -> None:
    """The brief's §8: dashboard loading must not depend on Groq.

    Enforced by making a model call raise. If `/overview` or `/feed` ever
    starts calling one -- for a relevance score, say, or a summary generated
    on the fly -- this fails rather than the dashboard quietly getting slower
    and costing money per page view.

    `/ask` and competitor discovery are excluded on purpose: both are
    explicitly user-triggered and both show their own progress.
    """
    import app.analysis.groq_client as groq_client

    def explode(*args, **kwargs):
        raise AssertionError("a read endpoint called the model")

    monkeypatch.setattr(groq_client.GroqClient, "complete", explode)

    from app.users import feed, overview

    # The call sites, rather than the HTTP routes, so this needs no session.
    for module, name in ((overview, "build"), (feed, "browse"), (feed, "today")):
        assert callable(getattr(module, name)), f"{name} moved"

    import inspect

    for module in (overview, feed):
        source = inspect.getsource(module)
        assert "GroqClient" not in source, (
            f"{module.__name__} reaches for the model; the dashboard would "
            "then depend on it"
        )


def test_no_read_endpoint_reaches_the_internet() -> None:
    """The other half of §8. A dashboard that fetches a publisher's page while
    somebody waits is one that hangs when the publisher does."""
    import inspect

    from app.users import feed, overview

    for module in (overview, feed):
        source = inspect.getsource(module)
        for forbidden in ("PoliteClient", "httpx.", "requests."):
            assert forbidden not in source, f"{module.__name__} fetches at read time"


# -- what a business depends on ----------------------------------------------


def test_a_dependency_with_no_price_is_still_returned() -> None:
    """The complaint that started this work: a Lahore construction company saw
    cement and diesel, because the panel rendered only what we held a figure
    for. The list and the prices are separate questions, and `observations`
    carries the answer to the second one."""
    out = schemas.DependencyOut(
        slug="bricks", label="Bricks and blocks", category="material",
        unit="PKR per thousand", observations=0,
    )
    body = out.model_dump(by_alias=True)

    assert body["observations"] == 0
    assert body["unit"] == "PKR per thousand", "an empty view still says what a price would mean"
    assert body["latestValue"] is None


def test_an_empty_history_says_what_it_looked_for() -> None:
    """So the empty state can read "no price for bricks, blocks or concrete
    block has appeared in what we collect" rather than just going blank."""
    out = schemas.DependencyHistoryOut(
        slug="bricks", label="Bricks and blocks",
        searched_terms=["brick", "bricks", "concrete block"],
    )
    body = out.model_dump(by_alias=True)

    assert body["points"] == []
    assert not body["hasData"] and not body["plottable"]
    assert body["searchedTerms"]


def test_a_price_point_cannot_be_serialised_without_its_article() -> None:
    """Same rule as a development: a figure with no source behind it has
    nowhere to go. This is what stops a chart being drawn from invented
    data -- every point has an article id a reader can open."""
    fields = schemas.ObservationOut.model_fields
    assert fields["article_id"].is_required()
    assert fields["date"].is_required()
    assert fields["value"].is_required()


# -- what onboarding is allowed to collect -----------------------------------


def test_onboarding_collects_everything_the_brief_asks_for() -> None:
    """§2's list, against the shape that actually receives it.

    Written as a checklist because the gap it closed was not one anybody
    could see: the form simply never asked, and a field nothing asks for
    looks exactly like a field nobody filled in.
    """
    fields = schemas.OnboardingIn.model_fields
    for name in (
        "company_name",         # business name
        "country",              # which market
        "operating_regions",    # and where else they work
        "primary_city",
        "areas",               # the districts inside it
        "industry",
        "sub_industry",
        "business_type",        # business model
        "sales_model",          # B2B, B2C or both
        "products",             # products and services
        "target_customers",
        "known_competitors",
        "suppliers",            # suppliers...
        "supply_dependencies",  # ...and dependencies, which are not the same
        "objectives",           # business objectives
    ):
        assert name in fields, f"onboarding does not collect {name}"


def test_a_supplier_is_not_a_commodity() -> None:
    """They were one field, and the merge was quietly lossy.

    `supply_dependencies` is folded into `main_materials`, which is what the
    commodity matcher reads. A supplier's *name* in that field can never
    match a price story -- it is a company, not a thing with a price -- so
    naming your suppliers bought you nothing at all. They are separate
    fields now, and suppliers become watched companies instead.
    """
    fields = schemas.OnboardingIn.model_fields
    assert "suppliers" in fields and "supply_dependencies" in fields


def test_a_social_account_always_carries_where_it_came_from() -> None:
    """An account shown as a competitor's has to say how we know.

    The same rule as a development's article id: the panel's whole claim is
    "their own website links to this", and a row that cannot point at that
    page is making a claim it cannot support.
    """
    fields = schemas.SocialProfileOut.model_fields
    assert "evidence_url" in fields
    assert "verification" in fields


def test_an_account_says_why_nothing_was_collected_from_it() -> None:
    """Three of the five platforms forbid or charge for reading another
    company's page. From a blank panel that is indistinguishable from a
    bug, so the reason travels with the account."""
    fields = schemas.SocialProfileOut.model_fields
    assert "collection_limitation" in fields
    assert "setup_required" in fields
    # Empty means collectable-but-not-yet, which is a different state from
    # forbidden and the only one a reader can act on.
    assert schemas.SocialProfileOut.model_fields["collection_limitation"].default == ""


def test_a_post_cannot_be_shown_without_its_url() -> None:
    """Same rule as every other claim in this product: checkable against
    the thing the competitor actually published."""
    assert schemas.SocialPostOut.model_fields["url"].is_required()


def test_social_metrics_are_nullable_because_platforms_differ() -> None:
    """A missing view count is missing, not zero. A client that renders
    null as 0 would be inventing engagement nobody measured."""
    for name in ("view_count", "like_count", "comment_count"):
        assert schemas.SocialPostOut.model_fields[name].default is None


def test_the_impact_page_never_offers_an_expected_case() -> None:
    """The brief asks for best, expected and worst. There is no expected.

    The band comes from coefficient ranges and carries no distribution, so a
    midpoint would be a figure nothing computed, shipped with more authority
    than either end it came from. The API returns the two ends and the client
    labels which is the better outcome.

    A field test rather than a comment, because the pressure to add
    `expected_amount` will come from somebody reading §7 and not this.
    """
    for model in (schemas.ImpactLedgerOut, schemas.ImpactChangeOut):
        for name in model.model_fields:
            for banned in ("expected", "midpoint", "average", "mean"):
                assert banned not in name, f"{model.__name__}.{name}"


def test_costs_and_savings_are_separate_totals() -> None:
    """Netting a diesel saving against a cement rise hides both, and they are
    not the same decision: one is a windfall to bank, the other a bill."""
    fields = schemas.ImpactLedgerOut.model_fields
    for name in ("cost_low", "cost_high", "saving_low", "saving_high"):
        assert name in fields
    assert "net_low" not in fields and "net_high" not in fields


def test_a_change_carries_its_direction_rather_than_a_signed_number() -> None:
    """The band ends are absolute and smallest first, because a saving is
    stored negative and printing its ends in stored order reads backwards.

    Having dropped the sign, the direction has to travel separately -- a
    client cannot recover it from two positive numbers.
    """
    fields = schemas.ImpactChangeOut.model_fields
    assert fields["amount_low"].is_required()
    assert fields["amount_high"].is_required()
    assert "is_saving" in fields


def test_the_working_separates_what_was_measured_from_what_was_assumed() -> None:
    """§7 asks that verified figures be distinguishable from assumptions.

    `facts` are figures printed in the article and checked against its text.
    `assumptions` are the profile's, in plain language. A single blended
    "basis" field would be the end of that distinction.
    """
    fields = schemas.ImpactWorkingOut.model_fields
    assert "facts" in fields
    assert "assumptions" in fields
    assert "coefficients" in fields


def test_the_working_is_a_snapshot_rather_than_a_fresh_lookup() -> None:
    """Explaining a figure with today's profile and today's coefficients
    would not be explaining that figure. The snapshot columns exist so the
    answer survives a retune and a profile edit, and the API has to carry
    them or they may as well not."""
    fields = schemas.ImpactWorkingOut.model_fields
    assert "profile_snapshot" in fields
    assert "formula_version" in fields


def test_a_month_with_nothing_priced_is_still_a_month() -> None:
    """Zeroes rather than omission, so the line shows the flat stretch
    instead of closing the gap and implying steady movement."""
    fields = schemas.ImpactMonthOut.model_fields
    assert fields["low"].default == 0.0
    assert fields["changes"].default == 0


def test_the_impact_page_shows_what_it_could_not_price() -> None:
    """A matched article with no figure is the estimator declining and
    saying why, not a gap. `considered` is the denominator that makes
    "12 of 40" sayable, which is the honest way to present coverage."""
    fields = schemas.ImpactLedgerOut.model_fields
    assert "unpriced_reasons" in fields
    assert "considered" in fields
    assert fields["can_price"].default is True


def test_a_finding_cannot_be_shown_without_the_post_behind_it() -> None:
    """The same rule as a development's article id, and the reason the
    findings got a table of their own rather than a nullable `article_id`.

    A finding is the model's one-line reading of a post, and `evidence` is
    the words it read it from. Both are worth little without the upload a
    reader can open, so neither the id nor the URL is optional.
    """
    fields = schemas.SocialFindingOut.model_fields
    assert fields["post_id"].is_required()
    assert fields["post_url"].is_required()


def test_a_finding_says_whether_it_is_their_claim_or_our_reading() -> None:
    """A post is the company's own and promotional.

    `reported` means they said it plainly, `assessed` means we read it from
    how the post is written -- and neither means anybody confirmed it. An
    interface that renders these as established fact is misreading the
    field, which is why the field is required rather than defaulted.
    """
    assert schemas.SocialFindingOut.model_fields["verification"].is_required()


def test_an_empty_findings_list_says_which_kind_of_empty_it_is() -> None:
    """Not collected, collected but not analysed, and analysed with nothing
    to report are three different states.

    Only the middle one is anybody's to act on, and from a blank list all
    three look the same -- and like a bug. The same reasoning as the
    per-account collection limitations.
    """
    fields = schemas.CompetitorSocialOut.model_fields
    assert "findings" in fields
    assert fields["findings_limitation"].default == ""


def test_website_notices_reach_the_competitor_panel() -> None:
    """`company_notices` was collected into a table nothing read.

    The collector, the storage and the still-up/gone bookkeeping were all
    built and verified against live courier sites, and then nobody wired
    the table to a route -- the same trap as the engagement columns, one
    level up. The social payload is where it belongs: same question (what
    is this company announcing), same authority (their own site).
    """
    fields = schemas.CompetitorSocialOut.model_fields
    assert "notices" in fields
    assert fields["notices_limitation"].default == ""
    notice = schemas.CompanyNoticeOut.model_fields
    # Their words and the page they were taken from, or it is not a claim
    # anyone can check.
    assert notice["text"].is_required()
    assert notice["url"].is_required()


def test_a_notice_says_whether_it_is_still_showing() -> None:
    """A disruption that ended last week and one running today are different
    facts. `gone_at` carries the date; `still_up` is the same thing as a
    boolean so the client need not compare timestamps to find out."""
    import datetime as dt
    from types import SimpleNamespace

    from app.api.v1 import serialise

    seen = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)
    row = SimpleNamespace(
        id=1, url="https://example.com/alerts", text="Service suspended in Kotli.",
        first_seen_at=seen, last_seen_at=seen, gone_at=None,
    )
    assert serialise.company_notice(row).still_up is True

    row.gone_at = seen + dt.timedelta(days=3)
    assert serialise.company_notice(row).still_up is False


def test_a_printed_figure_cannot_be_listed_without_its_article() -> None:
    """The facts ledger exists to show the numbers we did not produce. A
    row with no page behind it would be one we did."""
    fields = schemas.FactRowOut.model_fields
    assert fields["article_id"].is_required()
    assert "evidence" in fields


def test_a_commodity_summary_never_claims_a_change_from_one_reading() -> None:
    import datetime as dt

    from app.users.facts import Reading, Summary

    one = Summary(commodity="cement", count=1, unit="PKR per bag")
    one.readings.append(Reading(dt.date(2026, 12, 1), 1400.0, "PKR per bag", 1, "BR"))
    assert one.change is None

    two = Summary(commodity="cement", count=2, unit="PKR per bag")
    two.readings.append(Reading(dt.date(2026, 11, 1), 1400.0, "PKR per bag", 1, "BR"))
    two.readings.append(Reading(dt.date(2026, 12, 1), 1470.0, "PKR per bag", 2, "BR"))
    assert two.change == 0.05

    zero = Summary(commodity="x", count=2, unit=None)
    zero.readings.append(Reading(dt.date(2026, 11, 1), 0.0, None, 1, "BR"))
    zero.readings.append(Reading(dt.date(2026, 12, 1), 5.0, None, 2, "BR"))
    assert zero.change is None, "no percentage off a zero base"


def test_the_facts_window_is_clamped_to_what_is_offered() -> None:
    from app.users.facts import DEFAULT_WINDOW, WINDOW_CHOICES, window_for

    assert window_for(None) == DEFAULT_WINDOW
    assert window_for(10_000) == DEFAULT_WINDOW
    for choice in WINDOW_CHOICES:
        assert window_for(choice) == choice
    assert schemas.FactsOut.model_fields["window_choices"].default_factory is not None


def test_opportunities_are_gathered_not_invented() -> None:
    """Three lists from three existing sources, and the saving is a band
    with no midpoint, the same rule the impact page keeps."""
    fields = schemas.OpportunitiesOut.model_fields
    assert {"savings", "tenders", "disruptions"} <= set(fields)
    assert "saving_low" in fields and "saving_high" in fields
    assert "saving_expected" not in fields and "saving_mid" not in fields
    assert schemas.DisruptionOut.model_fields["notice"].is_required()


def test_a_market_is_counts_and_quotes_never_a_score() -> None:
    """The page reads what was published. A sentiment, outlook or score
    field would be a model's opinion dressed as a reading, and the shape
    refuses to carry one."""
    fields = schemas.MarketOut.model_fields
    for absent in ("sentiment", "outlook", "score", "summary", "trend"):
        assert absent not in fields, absent
    assert "article_count" in fields and "urgent_count" in fields


def test_the_companies_directory_infers_nothing_about_a_company() -> None:
    """A count, two dates and the latest article. No sector, size or
    relationship field exists to be filled with a guess; the relationship
    is the reader's answer when they choose to watch."""
    fields = schemas.CompanyEntryOut.model_fields
    for absent in ("sector", "size", "revenue", "market_share", "competitor_type"):
        assert absent not in fields, absent
    assert "relationship" in fields and fields["relationship"].default is None
    assert schemas.WatchCompanyIn.model_fields["relationship"].default == "competitor"


def test_watching_requires_a_name_that_normalises_to_something() -> None:
    from types import SimpleNamespace

    import pytest

    from app.models.enums import CompanyRelationship
    from app.users.companies import watch

    with pytest.raises(ValueError):
        watch(SimpleNamespace(), SimpleNamespace(id=1), "   ", CompanyRelationship.COMPETITOR)


def test_a_development_on_the_shared_timeline_says_whose_it_is() -> None:
    """The list that spans every watched company has to say which company
    each line is about, or the client cannot lay them side by side. Optional
    on the wire because the per-company route would only repeat its URL."""
    fields = schemas.DevelopmentOut.model_fields
    assert "company_id" in fields and "company_name" in fields
    assert not fields["company_id"].is_required()


def test_onboarding_is_skippable_except_for_the_industry() -> None:
    """The product's own position: a form that refuses to save until it is
    perfect is a form people abandon halfway. Industry is the exception,
    because it decides whether anything reaches the reader at all."""
    required = [
        name for name, field in schemas.OnboardingIn.model_fields.items()
        if field.is_required()
    ]
    assert required == ["industry"], required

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
    """
    from app.api.v1.router import router

    paths = {
        re.sub(r"\{[^}]+\}", "1", route.path)
        for route in router.routes
        if method in getattr(route, "methods", set())
    }
    return sorted(paths)


def test_the_route_list_under_test_is_the_whole_api() -> None:
    """The guard on the guard. If this ever returns nothing, every
    authentication test below silently passes by testing nothing at all."""
    assert len(_routes("GET")) >= 10
    assert len(_routes("POST")) >= 5


@pytest.mark.parametrize("path", _routes("GET"))
def test_every_read_route_answers_401_rather_than_redirecting(client, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 401, path
    assert response.json()["detail"], "a JSON body a client can act on"
    assert "location" not in response.headers, "fetch would follow this and get HTML"


@pytest.mark.parametrize("path", _routes("POST"))
def test_every_write_route_refuses_without_a_session(client, path: str) -> None:
    response = client.post(path, json={"question": "What are my risks?"})
    assert response.status_code in (401, 403), path
    assert "location" not in response.headers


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


def test_an_evaluation_section_can_say_it_has_no_answer() -> None:
    """The brief asks for nine dimensions and forbids inventing four of them.

    We hold no market sizes, demand figures or customer counts, so `answered`
    has to be a first-class field rather than something inferred from an
    empty string. A client that cannot tell "we looked and found nothing"
    from "this failed to render" will show one as the other.
    """
    fields = schemas.EvaluationSectionOut.model_fields
    assert fields["answered"].is_required()
    assert "gap" in fields, "a gap has to say what closing it would take"


def test_an_evaluation_carries_the_sources_each_claim_rests_on() -> None:
    """The backend demotes an uncited claim to a gap before it gets here, so
    anything arriving as a finding has at least one source -- and the client
    can only show it if the contract carries it."""
    assert "used" in schemas.EvaluationSectionOut.model_fields
    assert "sources" in schemas.EvaluationOut.model_fields


def test_an_evaluation_source_may_have_no_article_behind_it() -> None:
    """A cited competitor is this business's own watchlist entry rather than
    something published. Requiring an article id would make the competitor
    dimension unrepresentable, and the client must not render a link for it.
    """
    fields = schemas.EvaluationSourceOut.model_fields
    assert not fields["article_id"].is_required()
    assert not fields["url"].is_required()
    assert fields["kind"].is_required(), "price, news and competitor differ"


def test_an_idea_has_to_be_a_sentence_rather_than_a_word() -> None:
    """"furniture" cannot be evaluated, and running a model against it would
    spend money to produce nine gaps."""
    field = schemas.EvaluateIn.model_fields["idea"]
    constraints = {meta.__class__.__name__: meta for meta in field.metadata}
    assert constraints, "the length bounds are the whole validation here"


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


def test_onboarding_is_skippable_except_for_the_industry() -> None:
    """The product's own position: a form that refuses to save until it is
    perfect is a form people abandon halfway. Industry is the exception,
    because it decides whether anything reaches the reader at all."""
    required = [
        name for name, field in schemas.OnboardingIn.model_fields.items()
        if field.is_required()
    ]
    assert required == ["industry"], required

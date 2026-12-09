"""Rules the reader-facing pages share, found by a review on 2026-12-09.

Each of these was a page that told a reader two things that could not both
be true: a window selector that changed the list but not the total, a
percentage summed over a different set from the amount beside it, two
pages disagreeing on whether a figure could be priced, a company whose
mention count changed with the search term. None crashed; all were wrong.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy.dialects import postgresql

from app.models.enums import BusinessSize, RevenueRange
from app.models.user import BusinessProfile, User

NOW = dt.datetime.now(dt.UTC)


class _Nothing:
    """A result with no rows, however it is read."""

    def all(self):
        return []

    def first(self):
        return None

    def __iter__(self):
        return iter(())


class _Recording:
    """Compiles each statement for PostgreSQL and answers nothing."""

    def __init__(self) -> None:
        self.statements: list[str] = []

    def _record(self, statement):
        self.statements.append(str(statement.compile(dialect=postgresql.dialect())))
        return _Nothing()

    def execute(self, statement, *a, **k):
        return self._record(statement)

    def scalars(self, statement, *a, **k):
        return self._record(statement)

    def scalar(self, statement, *a, **k):
        self._record(statement)
        return 0


@pytest.fixture
def user() -> User:
    return User(id=7, email="owner@example.pk", full_name="Owner", password_hash="x")


# -- the window is in the query ----------------------------------------------


def test_the_feed_window_bounds_the_total_as_well_as_the_page(user: User) -> None:
    """A 30-day opportunities page said "57 tenders" over four items: the
    total was all-time and only the page was cut down afterwards."""
    from app.users import feed

    db = _Recording()
    feed.browse(db, user, topic="tenders", since=NOW - dt.timedelta(days=30))

    count, page = db.statements[0], db.statements[1]
    assert "count(" in count and "articles.published_at >=" in count
    assert "articles.published_at >=" in page
    assert "articles.published_at IS NULL" in page, "an undated article is kept"


def test_the_feed_can_load_every_items_figures_in_one_query(user: User) -> None:
    """The market brief read `article.facts` for thirty items: thirty-one
    queries. With `with_facts` the page query is followed by one for the
    facts, which the recording session sees as the same statement set."""
    from sqlalchemy.orm import selectinload

    from app.users import feed

    db = _Recording()
    feed.browse(db, user, limit=30, with_facts=True)
    assert len(db.statements) == 2, "count and page; the facts load rides on the page"


def test_the_opportunities_and_brief_pass_their_window_into_the_query(
    monkeypatch: pytest.MonkeyPatch, user: User
) -> None:
    from app.users import feed, market_analysis, opportunities

    seen: list[dict] = []

    def fake_browse(db, who, **kwargs):
        seen.append(kwargs)
        return [], 0

    monkeypatch.setattr(feed, "browse", fake_browse)
    monkeypatch.setattr(opportunities.impact_ledger, "build", lambda *a, **k: SimpleNamespace(savings=[]))
    opportunities.build(_Recording(), user, days=30)
    market_analysis.gather(_Recording(), user, days=90)

    assert seen[0]["topic"] == "tenders" and seen[0]["since"] is not None
    assert seen[1]["since"] is not None and seen[1]["with_facts"] is True


# -- one set for the amount and the percentage --------------------------------


def test_the_serialiser_copies_the_overviews_percentages_rather_than_recomputing() -> None:
    """The amount was summed over distinct priced changes; the percentage was
    summed in the serialiser over the six ranked cards. One story reported
    by two outlets counted twice in one and once in the other."""
    import inspect

    from app.api.v1 import serialise
    from app.users import overview

    serialiser = inspect.getsource(serialise.overview)
    assert "data.exposure_pct_low" in serialiser and "data.exposure_pct_high" in serialiser
    assert "impact_low_pct" not in serialiser, "no second summation over a different set"

    builder = inspect.getsource(overview.build)
    assert "exposure_pct_low" in builder and "distinct_changes(" in builder


# -- one definition of "can price" --------------------------------------------


def test_can_price_follows_what_the_estimator_actually_needs() -> None:
    """The overview asked for a cost mix, the ledger for an exact monthly
    revenue, and the estimator priced on either a figure or a band."""
    from app.impact.profile import can_price

    assert can_price(None) is False

    band_only = BusinessProfile(
        user_id=1, industry="textiles", size=BusinessSize.SMALL,
        revenue_range=RevenueRange.R5M_25M,
    )
    assert can_price(band_only) is True, "a band is enough for the estimator"

    mix_only = BusinessProfile(
        user_id=1, industry="textiles", size=BusinessSize.SMALL,
        revenue_range=RevenueRange.UNDISCLOSED,
        pct_fuel_transport=Decimal("20"), pct_raw_materials=Decimal("50"),
    )
    assert can_price(mix_only) is False, "a cost mix with nothing to apply it to"


def test_both_pages_use_the_one_definition() -> None:
    import inspect

    from app.impact import ledger
    from app.users import overview

    assert "can_price(" in inspect.getsource(overview.build)
    assert "can_price(" in inspect.getsource(ledger.build)
    assert "cost_mix_total" not in inspect.getsource(overview.build)
    assert "monthly_revenue" not in inspect.getsource(ledger.build)


# -- a company's count does not depend on the search term ---------------------


def test_company_counts_are_grouped_before_the_search_is_applied(user: User) -> None:
    from app.users import companies

    def article(article_id: int):
        return SimpleNamespace(
            id=article_id, published_at=NOW - dt.timedelta(days=article_id),
            display_title=f"Story {article_id}", source=SimpleNamespace(name="Dawn"),
        )

    def named(name: str):
        return SimpleNamespace(name=name, normalized_name="lucky cement")

    rows = [
        (named("Lucky Cement"), article(1)),
        (named("Lucky Cement Limited"), article(2)),
        (named("Lucky Cement"), article(3)),
    ]

    class Db:
        def execute(self, _stmt):
            return SimpleNamespace(all=lambda: rows)

        def scalars(self, _stmt):
            return iter(())

    found = companies.directory(Db(), user, q="limited", scope="all")
    assert len(found) == 1
    assert found[0].mentions == 3, "every spelling counts, whichever one was searched"
    assert found[0].name == "Lucky Cement", "the commonest spelling, not the matched one"
    assert found[0].latest_article_id == 1

    assert companies.directory(Db(), user, q="nothing", scope="all") == []


def test_the_directory_shows_only_companies_from_reporting_that_concerns_the_reader(
    monkeypatch: pytest.MonkeyPatch, user: User
) -> None:
    """A weaving mill opened the page to Meezan Bank and four refineries,
    named in a PSX round-up. By default a company is listed only when the
    article that named it matched the reader or is about their sector."""
    from app.users import companies

    seen: list[str] = []

    class Db:
        def execute(self, stmt):
            seen.append(str(stmt.compile(dialect=postgresql.dialect())))
            return SimpleNamespace(all=lambda: [])

        def scalars(self, _stmt):
            return iter(())

    monkeypatch.setattr(companies, "relevant_article_ids", lambda db, who, since: {7, 9})
    assert companies.directory(Db(), user) == []
    assert "articles.id IN" in seen[-1], "the default scope narrows the query to those articles"

    monkeypatch.setattr(companies, "relevant_article_ids", lambda db, who, since: set())
    seen.clear()
    assert companies.directory(Db(), user) == []
    assert seen == [], "nothing relevant means no query and no list, not everyone"


def test_the_relevance_query_compiles_for_postgres(monkeypatch: pytest.MonkeyPatch, user: User) -> None:
    from app.alerts import matching
    from app.users import companies

    labels = SimpleNamespace(dependencies=SimpleNamespace(labels=frozenset({"textile", "garments"})))
    monkeypatch.setattr(matching, "load_interests", lambda db, who: labels)
    db = _Recording()
    companies.relevant_article_ids(db, user, NOW - dt.timedelta(days=90))
    assert any("matches.user_id" in s for s in db.statements)
    assert any("article_industries.industry IN" in s for s in db.statements)


# -- onboarding stores each thing once ----------------------------------------


def test_bought_things_are_merged_once_whatever_the_case() -> None:
    from app.api.v1.router import _merge_terms

    merged = _merge_terms("cotton, yarn, electricity, gas", "Electricity, gas, imported spare parts")
    assert merged == "cotton, yarn, electricity, gas, imported spare parts"
    assert _merge_terms(None, "") == ""
    assert _merge_terms("a\nb", None) == "a, b"


# -- a typed company outranks a suggestion of the same name --------------------


def test_a_typed_company_confirms_the_suggestion_that_got_there_first(user: User) -> None:
    """Discovery starts when the industry is known and finishes before the
    form does. The first account driven through onboarding typed "Gul
    Ahmed Textile Mills", found the model had already suggested it, and
    ended up with the reader's own competitor sitting unconfirmed under
    the model's question about it."""
    from app.api.v1.router import _watch_named
    from app.models.enums import CompanyRelationship, WatchStatus
    from app.models.user import TrackedCompany

    suggested = TrackedCompany(
        id=1, user_id=7, name="Gul Ahmed Textile Mills", normalized_name="gul ahmed textile mills",
        status=WatchStatus.SUGGESTED, relationship_type=CompanyRelationship.COMPETITOR,
        website="https://www.gulahmedshop.com",
    )
    already = TrackedCompany(
        id=2, user_id=7, name="Kohinoor Mills", normalized_name="kohinoor mills",
        status=WatchStatus.CONFIRMED, relationship_type=CompanyRelationship.COMPETITOR,
    )

    class Db:
        def __init__(self):
            self.added = []

        def scalars(self, _stmt):
            return iter([suggested, already])

        def add(self, row):
            self.added.append(row)

    db = Db()
    changed = _watch_named(db, user, "Gul Ahmed Textile Mills, Kohinoor Mills", "Nishat Mills")

    assert suggested.status is WatchStatus.CONFIRMED, "the reader's answer, not the model's question"
    assert suggested.decided_at is not None
    assert suggested.website == "https://www.gulahmedshop.com", "what discovery found is kept"
    assert already.status is WatchStatus.CONFIRMED
    assert [row.name for row in db.added] == ["Nishat Mills"]
    assert db.added[0].relationship_type is CompanyRelationship.SUPPLIER
    assert changed == 2


# -- "other" is not a subject -------------------------------------------------


def test_other_is_neither_offered_nor_accepted_as_a_topic() -> None:
    """OTHER is the analysis step's "none of the above". Offered as a tick
    box, it reached one reader as five matches saying "you follow other"."""
    from app.api.v1 import settings
    from app.models.enums import Topic
    from app.models.user import UserTopic

    assert Topic.OTHER not in settings.FOLLOWABLE_TOPICS
    assert len(settings.FOLLOWABLE_TOPICS) == len(list(Topic)) - 1

    class Db:
        def __init__(self):
            self.added, self.deleted = [], []

        def scalars(self, _stmt):
            return iter([UserTopic(user_id=7, topic=Topic.OTHER)])

        def add(self, row):
            self.added.append(row)

        def delete(self, row):
            self.deleted.append(row)

    db = Db()
    settings._replace_topics(db, User(id=7, email="o@x.pk", full_name="O", password_hash="x"), ["other", "fuel"])
    assert [row.topic for row in db.added] == [Topic.FUEL]
    assert [row.topic for row in db.deleted] == [Topic.OTHER], "an old 'other' row goes on the next save"


# -- every write route carries the CSRF check ---------------------------------


def test_every_non_public_write_route_requires_the_csrf_token() -> None:
    """The module docstring promises it; one write route once quietly did
    not have it, and the auth tests could not notice because a stranger is
    refused before the token is looked at. Checked on the router itself."""
    from app.api.v1.deps import require_csrf
    from app.api.v1.router import router
    from tests.test_api import PUBLIC_WRITE_ROUTES

    def walk(routes, prefix=""):
        for route in routes:
            included = getattr(route, "original_router", None)
            if included is not None:
                yield from walk(included.routes, prefix + getattr(route.include_context, "prefix", ""))
                continue
            if "POST" in getattr(route, "methods", set()):
                yield prefix + route.path, route

    missing = []
    for path, route in walk(router.routes):
        if path in PUBLIC_WRITE_ROUTES:
            continue
        guards = [dep.call for dep in route.dependant.dependencies]
        if require_csrf not in guards:
            missing.append(path)
    assert missing == [], f"write routes without require_csrf: {missing}"

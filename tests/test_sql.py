"""Every query the application builds has to be valid PostgreSQL.

These tests exist because of a bug that four hundred passing tests did not
catch. `app/users/feed.py` ordered its results with

    desc(Article.published_at.nullslast())

which SQLAlchemy compiles to `... NULLS LAST DESC`. Postgres rejects that
outright, so the dashboard and the alerts list answered 500 the first time
they ever ran against a real database -- while the test suite, which has no
database and never compiled the statement, stayed green. The modifier has to
come after the direction: `Article.published_at.desc().nullslast()`.

The fix for a whole class of bug is not a test for that one ordering. It is to
compile every statement these modules build against the PostgreSQL dialect,
which is most of what a database would have told us and needs no database to
do it. A statement that cannot be compiled cannot be executed either.

The session below is a stub that records each statement and returns nothing.
That is enough: we are checking the SQL, not the rows.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest
from sqlalchemy.dialects import postgresql

from app.impact import engine as impact_engine
from app.models.enums import BusinessSize, RevenueRange, Topic, Urgency
from app.models.user import BusinessProfile, User
from app.users import feed


class Result:
    """Whatever a caller asks of a result, from no rows."""

    def all(self):
        return []

    def first(self):
        return None

    def one_or_none(self):
        return None

    def __iter__(self):
        return iter(())


class RecordingSession:
    """A Session that compiles each statement instead of running it.

    Compiling is the assertion. `str(statement)` would not do -- it uses the
    default dialect, which happily renders SQL no Postgres will accept.
    """

    def __init__(self) -> None:
        self.statements: list[str] = []

    def _record(self, statement):
        compiled = statement.compile(dialect=postgresql.dialect())
        self.statements.append(str(compiled))
        return Result()

    def execute(self, statement, *args, **kwargs):
        return self._record(statement)

    def scalars(self, statement, *args, **kwargs):
        return self._record(statement)

    def scalar(self, statement, *args, **kwargs):
        self._record(statement)
        return 0

    def get(self, *args, **kwargs):
        return None

    def add(self, *args, **kwargs):
        return None

    def commit(self):
        return None


@pytest.fixture
def db() -> RecordingSession:
    return RecordingSession()


@pytest.fixture
def user() -> User:
    person = User(
        id=7, email="owner@hussaintraders.pk", full_name="Imran Hussain",
        password_hash="x", digest_hour=8,
    )
    person.profile = BusinessProfile(
        id=1, user_id=7, industry="construction", size=BusinessSize.SMALL,
        revenue_range=RevenueRange.R5M_25M,
        monthly_revenue=Decimal("12000000"),
        pct_fuel_transport=Decimal("18"), pct_raw_materials=Decimal("45"),
        pct_energy=Decimal("8"), pct_labour=Decimal("22"), pct_other=Decimal("7"),
        pct_imported_materials=Decimal("30"), pct_usd_exposure=Decimal("15"),
    )
    return person


# -- the feed ----------------------------------------------------------------


def test_the_dashboard_query_compiles_for_postgres(db, user) -> None:
    """The one that was broken. `today` is what /dashboard runs."""
    feed.today(db, user)
    assert db.statements


def test_the_alerts_query_compiles_with_every_filter_on(db, user) -> None:
    feed.browse(
        db, user, topic=Topic.FUEL.value, urgency=Urgency.HIGH.value,
        unread_only=True, bookmarked_only=True, search="cement", offset=25,
    )
    assert db.statements


def test_the_single_alert_query_compiles(db, user) -> None:
    assert feed.one(db, user, 42) is None
    assert db.statements


def test_the_unread_count_compiles(db, user) -> None:
    feed.unread_count(db, user)
    assert db.statements


def test_the_sources_page_query_compiles_for_postgres(db, user) -> None:
    """A window function over a join, then two reads of the subquery. The
    nulls-last modifier sits inside an OVER clause here, which is a place
    the ordering bug above could come back by a different door."""
    from app.users import sources

    sources.build(db, user, days=90, q="dawn")
    assert any("row_number() OVER" in statement for statement in db.statements)
    assert any("DESC NULLS LAST" in statement for statement in db.statements)


def test_the_newsletters_page_queries_compile_for_postgres(db, user) -> None:
    """An outer join on a two-column condition and an IN over an enum."""
    from app.models.enums import DeliveryStatus, NotificationKind
    from app.models.matching import Notification
    from app.users import newsletters

    newsletters.build(db, user)

    # `rebuild` reads one row first and stops if there is none; the stub's
    # scalar() answers 0, so hand it a row to make it reach the join.
    class WithOneIssue(RecordingSession):
        def scalar(self, statement, *args, **kwargs):
            self._record(statement)
            return Notification(
                id=1, user_id=7, kind=NotificationKind.DIGEST,
                status=DeliveryStatus.SENT, created_at=dt.datetime.now(dt.UTC),
            )

    found = WithOneIssue()
    newsletters.rebuild(found, user, 1)
    assert any("LEFT OUTER JOIN matches" in statement for statement in found.statements)


def test_the_monitoring_page_queries_compile_for_postgres(db, user) -> None:
    """A GROUP BY over an enum column and a text column, after the
    interests loader's own four queries."""
    from app.users import monitoring

    monitoring.build(db, user, days=30)
    assert any("GROUP BY matches.reason, matches.matched_value" in s for s in db.statements)


def test_only_confirmed_companies_are_watched_anywhere(db, user) -> None:
    """"Nothing is watched until you say so" is printed on the onboarding
    page. On 2026-12-09 the first account driven through it had four
    model-suggested names in its overview's "companies you watch", and the
    matcher was feeding its alerts from them. Every query that decides what
    a reader watches must say CONFIRMED; the timeline's always did."""
    from app.alerts import matching
    from app.users import overview

    matching.load_interests(db, user)
    feed.company_mentions(db, user, since=dt.datetime.now(dt.UTC))
    overview.competitor_moves(db, user, dt.datetime.now(dt.UTC))

    watchlist_reads = [s for s in db.statements if "FROM tracked_companies" in s and "tracked_companies.user_id" in s]
    assert watchlist_reads, "the queries under test were not issued"
    for statement in watchlist_reads:
        assert "tracked_companies.status" in statement, statement


# -- the estimator -----------------------------------------------------------


def test_the_estimate_batch_query_compiles(db) -> None:
    """The outer join that finds matches with no estimate yet."""
    impact_engine.run_estimates(db)
    assert db.statements


def test_the_dashboard_estimates_query_compiles(db) -> None:
    impact_engine.recent_for(db, 7, dt.datetime.now(dt.UTC))
    assert db.statements


def test_the_coefficient_lookup_compiles(db) -> None:
    from app.impact.coefficients import load

    load(db, Topic.FUEL, "construction")
    assert db.statements


# -- the shape of an ordering ------------------------------------------------


def test_no_query_orders_by_nulls_last_before_a_direction(db, user) -> None:
    """The exact shape Postgres refused.

    SQLAlchemy will build it without complaint -- `desc(col.nullslast())` is
    valid Python and compiles to invalid SQL -- so the only place it can be
    caught short of a real database is here, in the text it produces.
    """
    feed.today(db, user)
    feed.browse(db, user)
    feed.one(db, user, 1)
    impact_engine.recent_for(db, 7, dt.datetime.now(dt.UTC))
    impact_engine.run_estimates(db)

    for sql in db.statements:
        assert "NULLS LAST DESC" not in sql.upper(), sql
        assert "NULLS FIRST DESC" not in sql.upper(), sql
        assert "NULLS LAST ASC" not in sql.upper(), sql


def test_the_batch_pass_also_picks_up_estimates_made_by_an_old_formula(db) -> None:
    """A formula fix has to reach the stored rows, not only the alert page.

    The page recomputes on sight, so a reader who opens the alert gets the new
    arithmetic either way. The dashboard reads what is stored, so without this
    a bumped formula version would leave it showing the figure -- or the
    refusal -- that the old version produced.
    """
    impact_engine.run_estimates(db)
    sql = " ".join(db.statements)
    assert "formula_version" in sql, sql


def test_the_extraction_queue_compiles_for_postgres(db) -> None:
    """The body-fetch queue: pending or retryable, within the window, most
    credible source first."""
    from app.sources.extract import needs_body

    needs_body(db)
    assert db.statements


def test_the_coverage_query_compiles(db) -> None:
    """How much of the corpus we actually have the text of -- the ceiling on
    how much of the estimator can ever fire."""
    from app.sources.extract import coverage

    coverage(db)
    assert db.statements


def test_the_analysis_queue_compiles_and_waits_for_the_body(db) -> None:
    from app.analysis.pipeline import pending_articles

    pending_articles(db)
    assert any("body_status" in sql for sql in db.statements), db.statements


# -- migrations that read as correct and do nothing --------------------------


# -- startup evaluation ------------------------------------------------------


def test_the_startup_evidence_queries_compile_for_postgres(db, user) -> None:
    """Three queries, all ordering on `published_at`, which is nullable.

    The same shape that compiled to `NULLS LAST DESC` and answered 500 on
    the dashboard's first real request. Worth saying again here: this module
    had never run against a database when it was written, and the suite does
    not have one.
    """
    from app.startup import evaluate as startup

    startup.retrieve(db, user, "furniture", "PK")
    assert db.statements

    for sql in db.statements:
        assert "NULLS LAST DESC" not in sql.upper(), sql
        assert "NULLS FIRST DESC" not in sql.upper(), sql


def test_the_startup_competitor_query_is_scoped_to_one_user(db, user) -> None:
    """The price and news evidence is corpus-wide, which is right -- a cement
    price is not one business's property.

    The competitor half is not. A watchlist is a list of who a business
    considers a rival, and leaking it into another business's evaluation
    would be the one place this feature could expose a tenant to a tenant.
    """
    from app.startup import evaluate as startup

    startup.retrieve(db, user, "furniture", "PK")

    tracked = [sql for sql in db.statements if "tracked_companies" in sql.lower()]
    assert tracked, "no query touched the watchlist at all"
    for sql in tracked:
        assert "user_id" in sql.lower(), sql


# -- the impact page ---------------------------------------------------------


def test_the_impact_ledger_query_compiles_for_postgres(db, user) -> None:
    """What `/impact` runs on every load.

    It orders on `published_at`, which is nullable -- plenty of sources give
    no date -- so it is the same shape that produced `NULLS LAST DESC` and a
    500 on the dashboard's first real request.
    """
    from app.impact import ledger

    ledger.build(db, user)
    assert db.statements
    for sql in db.statements:
        assert "NULLS LAST DESC" not in sql.upper(), sql


def test_the_impact_working_query_is_scoped_to_one_user(db, user) -> None:
    """An estimate is computed against one business's profile.

    Shown to another it would be meaningless and none of their business, so
    the user is in the WHERE clause rather than checked afterwards -- a
    filter that cannot be forgotten by a later caller.
    """
    from app.impact import ledger

    ledger.working(db, user, 42)
    sql = db.statements[-1].lower()
    assert "user_id" in sql
    assert "article_id" in sql


# -- the social engine -------------------------------------------------------


def _company():
    """A tracked company with an id and nothing else. The queries need no more."""
    from app.models.user import TrackedCompany

    return TrackedCompany(id=3, user_id=7, name="Lucky Cement")


def test_the_social_analysis_queue_compiles_for_postgres(db) -> None:
    """Posts nobody has read yet, joined back to their company.

    Both of this module's queries order on a nullable column -- a post with
    no publication date is ordinary, because not every platform gives one --
    so both are exactly the shape that produced `NULLS LAST DESC` and a 500
    on the very first real request.
    """
    from app.social import analyse as social_analyse

    social_analyse.unanalysed(db, _company())
    assert db.statements


def test_the_social_findings_query_compiles_for_postgres(db) -> None:
    """What the competitors panel reads on every page load."""
    from app.social import analyse as social_analyse

    social_analyse.recent(db, _company())
    assert db.statements


def test_the_social_queries_order_nulls_after_a_direction(db) -> None:
    """The same guard as the feed, applied to the queries written since."""
    from app.social import analyse as social_analyse
    from app.social import collect as social_collect

    company = _company()
    social_analyse.unanalysed(db, company)
    social_analyse.recent(db, company)
    social_collect.recent(db, company)

    for sql in db.statements:
        assert "NULLS LAST DESC" not in sql.upper(), sql
        assert "NULLS FIRST DESC" not in sql.upper(), sql
        assert "NULLS LAST ASC" not in sql.upper(), sql


def test_no_migration_hides_a_constraint_inside_create_table() -> None:
    """`use_alter` in an `op.create_table` is silently discarded.

    The same shape of bug as the ordering this module was written for: a
    statement that reads as right and is not. SQLAlchemy honours `use_alter`
    in `metadata.create_all()`, where it can see the whole schema and emit a
    separate ALTER once both tables exist. Alembic's `op.create_table()`
    emits one statement for one table and leaves out a constraint it cannot
    place inline -- no warning, no error.

    `stories.lead_article_id` was declared that way in the initial schema, so
    for thirteen revisions the table had no foreign keys at all while the
    column advertised `ON DELETE SET NULL`. Deleting an article left a
    dangling pointer rather than a NULL. Comparing the ORM's metadata against
    a migrated database is what found it; 28 of 29 declared keys were there.

    A constraint that has to be added after both tables exist belongs in its
    own `op.create_foreign_key()`, which is what b6c04e9173da does.
    """
    import pathlib
    import re

    offenders: list[str] = []
    for path in sorted(pathlib.Path("alembic/versions").glob("*.py")):
        # Comments are stripped first. The migration that had this bug now
        # carries a note explaining it, and a scan for the bare word finds
        # the explanation and reports the file it is warning about.
        source = "\n".join(
            line for line in path.read_text(encoding="utf-8").splitlines()
            if not line.lstrip().startswith("#")
        )
        for block in re.finditer(r"op\.create_table\((.*?)\n    \)", source, re.DOTALL):
            if re.search(r"\buse_alter\s*=", block.group(1)):
                offenders.append(path.name)

    assert not offenders, (
        "these migrations pass use_alter inside op.create_table, where Alembic "
        f"discards it: {sorted(set(offenders))}. Add the constraint with a "
        "separate op.create_foreign_key() instead."
    )


def test_the_story_lead_article_key_is_created_by_a_migration() -> None:
    """The constraint the initial schema described but never built."""
    import pathlib

    created = any(
        "fk_stories_lead_article_id_articles" in source and "create_foreign_key" in source
        for source in (
            path.read_text(encoding="utf-8")
            for path in pathlib.Path("alembic/versions").glob("*.py")
        )
    )
    assert created, (
        "nothing creates fk_stories_lead_article_id_articles with an explicit "
        "op.create_foreign_key; declaring it inside op.create_table does not work"
    )


def test_the_development_vocabulary_matches_the_check_that_enforces_it() -> None:
    """A kind in Python and not in the CHECK fails on INSERT, in production.

    `vocab()` renders these columns as VARCHAR plus a CHECK constraint, which
    is what makes a hand-written UPDATE or a seed script as safe as the ORM.
    The cost it documents is that widening the enum needs a migration to
    widen the constraint, and nothing but this test notices if only one of
    the two happens.

    Adding CAMPAIGN and POSITIONING for the social work is exactly the change
    that could have gone half-done: the enum is read on every parse, so it
    would have looked fine until the first finding reached a real database.

    The stored form is the enum's NAME, not its value -- SQLAlchemy's default
    for a PEP-435 enum, and what every migration here writes.
    """
    import pathlib
    import re

    from app.models.enums import DevelopmentKind

    source = pathlib.Path(
        "alembic/versions/20261207_2000_social_findings.py"
    ).read_text(encoding="utf-8")
    block = re.search(r"KINDS_AFTER = \((.*?)\)", source, re.DOTALL)
    assert block, "could not find KINDS_AFTER in the social findings migration"

    in_check = set(re.findall(r'"([A-Z_]+)"', block.group(1)))
    in_python = {kind.name for kind in DevelopmentKind}

    assert in_check == in_python, (
        "app/models/enums.py and the social_findings migration disagree about "
        f"DevelopmentKind.\n  check:  {sorted(in_check)}\n  python: {sorted(in_python)}"
    )

"""Phase 1 schema tests.

These guard the rules that are easy to break by accident later: that the topic
list and its seed data cannot drift apart, that the "never show a full article"
rule stays structurally enforced, and that duplicate alerts remain impossible
at the database level rather than only in application code.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from app.models import Base
from app.models.content import Article, ArticleContent
from app.models.enums import IMPACT_QUANTIFIABLE, Topic

MIGRATIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"


def _load_migration(filename: str):
    path = MIGRATIONS / filename
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def seed():
    return _load_migration("20261204_2235_seed_topics.py")


# -- the topic list and its seed data must not drift apart ------------------


def test_every_topic_is_seeded(seed) -> None:
    seeded = {row[0] for row in seed.TOPICS}
    assert seeded == {t.value for t in Topic}


def test_seeded_quantifiable_flags_match_the_code(seed) -> None:
    """The impact estimator reads the frozenset; the UI reads the table.

    If these two disagree, a user is shown a rupee figure for a topic the
    formulas refuse to estimate, or the other way round.
    """
    seeded = {row[0] for row in seed.TOPICS if row[4]}
    assert seeded == {t.value for t in IMPACT_QUANTIFIABLE}


def test_each_topic_has_its_own_colour(seed) -> None:
    colours = [row[2] for row in seed.TOPICS]
    assert len(colours) == len(set(colours))
    assert all(c.startswith("#") and len(c) == 7 for c in colours)


# -- structural guarantees --------------------------------------------------


def test_article_table_holds_no_body_text() -> None:
    """The legal rule, enforced by the schema rather than by discipline.

    An Article must have no column that could contain the publisher's text, so
    that no query, serializer or admin template can leak one by accident. The
    body lives in article_content and has to be joined to deliberately.
    """
    forbidden = {"body", "text", "content", "full_text", "raw_text", "html"}
    columns = set(Article.__table__.columns.keys())
    assert columns & forbidden == set()
    assert "body" in ArticleContent.__table__.columns


def test_a_user_cannot_be_sent_the_same_article_twice() -> None:
    """Enforced by a unique constraint, not by a check in Python.

    A retried job or two workers during a deploy would defeat an
    application-level check; the constraint holds regardless.
    """
    from app.models.matching import Match, NotificationItem

    def unique_column_sets(model) -> list[set[str]]:
        return [
            {c.name for c in constraint.columns}
            for constraint in model.__table__.constraints
            if constraint.__class__.__name__ == "UniqueConstraint"
        ]

    assert {"user_id", "article_id"} in unique_column_sets(NotificationItem)
    assert {"user_id", "article_id"} in unique_column_sets(Match)


def test_every_table_has_a_primary_key() -> None:
    missing = [name for name, table in Base.metadata.tables.items() if not table.primary_key]
    assert missing == []


def test_deleting_a_user_leaves_nothing_behind() -> None:
    """Every foreign key into `users` cascades or nulls itself.

    What makes self-service account deletion one statement: the route runs
    `DELETE` on `users` and the schema does the rest. A table that merely
    restricted would make the route fail on the first reader who had used
    that feature, and a table with no rule at all would keep their rows
    under an id that no longer means anybody -- which is not "removed, with
    everything made from it", and that sentence is on the privacy page.
    """
    rules: dict[str, str | None] = {}
    for table in Base.metadata.sorted_tables:
        for fk in table.foreign_keys:
            if fk.column.table.name == "users":
                rules[f"{table.name}.{fk.parent.name}"] = fk.ondelete

    assert rules, "no table names a user; the model import is broken"
    offending = {name: rule for name, rule in rules.items() if rule not in ("CASCADE", "SET NULL")}
    assert not offending, offending

    # A column that keeps the row but forgets who must be nullable, or the
    # SET NULL rule fails at the moment it is needed.
    for table in Base.metadata.sorted_tables:
        for fk in table.foreign_keys:
            if fk.column.table.name == "users" and fk.ondelete == "SET NULL":
                assert fk.parent.nullable, f"{table.name}.{fk.parent.name} cannot be set null"


def test_vocabulary_columns_are_checked_by_the_database() -> None:
    """Fixed vocabularies must reach PostgreSQL as VARCHAR + CHECK.

    SQLAlchemy defaults create_constraint to False, which silently produces an
    unvalidated VARCHAR. This test fails if that default ever comes back.
    """
    from sqlalchemy import Enum

    enum_columns = [
        (table.name, column.name, column.type)
        for table in Base.metadata.tables.values()
        for column in table.columns
        if isinstance(column.type, Enum)
    ]
    assert enum_columns, "expected vocabulary columns to exist"
    unchecked = [
        f"{table}.{col}"
        for table, col, type_ in enum_columns
        if type_.native_enum or not type_.create_constraint
    ]
    assert unchecked == []


def test_timestamps_are_timezone_aware() -> None:
    """Storing naive local time is how an hour of articles goes missing twice
    a year. Every datetime column must carry its timezone."""
    from sqlalchemy import DateTime

    naive = [
        f"{table.name}.{column.name}"
        for table in Base.metadata.tables.values()
        for column in table.columns
        if isinstance(column.type, DateTime) and not column.type.timezone
    ]
    assert naive == []


# -- migrations -------------------------------------------------------------


def test_migrations_form_one_chain() -> None:
    """Exactly one head, and every down_revision points at a real revision."""
    revisions: dict[str, str | None] = {}
    for path in sorted(MIGRATIONS.glob("*.py")):
        module = _load_migration(path.name)
        revisions[module.revision] = module.down_revision

    assert revisions, "no migrations found"
    children = {down for down in revisions.values() if down is not None}
    heads = [rev for rev in revisions if rev not in children]
    assert len(heads) == 1, f"expected a single head, found {heads}"

    bases = [rev for rev, down in revisions.items() if down is None]
    assert len(bases) == 1, f"expected a single base, found {bases}"

    for down in revisions.values():
        if down is not None:
            assert down in revisions, f"{down} is referenced but does not exist"

"""Actually create the foreign key the initial schema only described.

`stories.lead_article_id` has been declared `ON DELETE SET NULL` since the
first migration, and has never had a foreign key behind it. The table has had
no constraints at all.

The cause is a quiet one. `stories` and `articles` point at each other --
a story has a lead article, an article belongs to a story -- so one of the
two constraints has to be added after both tables exist. SQLAlchemy's answer
is `use_alter=True`, which `metadata.create_all()` honours by emitting a
separate `ALTER TABLE` once the whole schema is laid out. Alembic's
`op.create_table()` has no such whole-schema view: it emits one statement for
one table, and a constraint it cannot place inline is simply left out. No
warning, no error, and a migration that reads exactly as though it worked.

Nothing caught it because the test suite has no database -- it compiles SQL
against the PostgreSQL dialect rather than executing it, which is what makes
it fast and is the right trade, but a constraint that is silently dropped at
execution is precisely the class of thing it cannot see. Comparing the ORM's
metadata against a migrated database is what found it, and 28 of the 29
foreign keys the migrations declare were present. This was the twenty-ninth.

**What it costs.** Deleting an article left any story pointing at it holding
a dangling id rather than NULL. `python -m app.cli seed-demo --purge` deletes
articles, so the path is live today; a retention job over old articles, which
this product will want, would have made it routine. `app/sources/collector.py`
re-reads the lead with `db.get()` and copes with None, so the damage was a
stale pointer rather than a crash -- but the schema was making a promise the
database was not keeping, which is the kind of thing you want to find before
it matters rather than after.

Dangling rows are nulled before the constraint goes on, because `ALTER TABLE
... ADD CONSTRAINT` validates existing rows and would otherwise refuse.

Revision ID: b6c04e9173da
Revises: a3f82d14c960
Create Date: 2026-12-07 11:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "b6c04e9173da"
down_revision: str | None = "a3f82d14c960"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONSTRAINT = "fk_stories_lead_article_id_articles"


def upgrade() -> None:
    # Any pointer left dangling by a delete that happened while there was no
    # constraint. Set to NULL, which is what the constraint would have done
    # at the time, and what every reader of the column already handles.
    op.execute(
        """
        UPDATE stories
           SET lead_article_id = NULL
         WHERE lead_article_id IS NOT NULL
           AND lead_article_id NOT IN (SELECT id FROM articles)
        """
    )
    op.create_foreign_key(
        CONSTRAINT,
        source_table="stories",
        referent_table="articles",
        local_cols=["lead_article_id"],
        remote_cols=["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(CONSTRAINT, "stories", type_="foreignkey")

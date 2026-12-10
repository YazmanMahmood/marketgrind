"""Read a listed competitor's PSX announcements.

A fourth way to collect a source: a company's page on the Pakistan Stock
Exchange data portal, where every material announcement it is obliged to
make is posted with a date, a title and the document. The `method` column
is a VARCHAR with a CHECK constraint (see app/models/base.py for why it is
not a native enum), so admitting the new value means rewriting the
constraint. Nothing is moved; no row changes.

Revision ID: c1d2e3f4a5b6
Revises: 9e4a7c2d5b18
Create Date: 2026-12-10 14:00:00
"""

from __future__ import annotations

from alembic import op

revision: str = "c1d2e3f4a5b6"
down_revision: str | None = "9e4a7c2d5b18"
branch_labels = None
depends_on = None

#: The naming convention prefixes "ck_sources_" itself; the stored name is
#: ck_sources_source_method.
CONSTRAINT = "source_method"
BEFORE = ("RSS", "HTML", "PDF")
AFTER = (*BEFORE, "PSX")


def _in_list(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


def upgrade() -> None:
    op.drop_constraint(CONSTRAINT, "sources", type_="check")
    op.create_check_constraint(CONSTRAINT, "sources", f"method IN ({_in_list(AFTER)})")


def downgrade() -> None:
    # A PSX source cannot survive the old constraint. Switched off and
    # re-labelled as a page rather than deleted: the row carries the company
    # it belongs to, and the articles it collected still point at it.
    op.execute("UPDATE sources SET method = 'HTML', enabled = false WHERE method = 'PSX'")
    op.drop_constraint(CONSTRAINT, "sources", type_="check")
    op.create_check_constraint(CONSTRAINT, "sources", f"method IN ({_in_list(BEFORE)})")

"""Let a source be a news search.

`sources.method` is a VARCHAR behind a CHECK constraint, by the rule at the
top of app/models/base.py: adding a value is a visible, deliberate change.
GDELT joins RSS, HTML, PDF and PSX. The rows themselves are registered by
app/sources/gdelt.py from the watchlists and the launched markets, not by
this migration.

Revision ID: a5b6c7d8e9f0
Revises: f4a5b6c7d8e9
Create Date: 2026-12-17 20:00:00
"""

from __future__ import annotations

from alembic import op

revision: str = "a5b6c7d8e9f0"
down_revision: str | None = "f4a5b6c7d8e9"
branch_labels = None
depends_on = None

CONSTRAINT = "source_method"
BEFORE = ("RSS", "HTML", "PDF", "PSX")
AFTER = (*BEFORE, "GDELT")


def _in_list(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


def upgrade() -> None:
    op.drop_constraint(CONSTRAINT, "sources", type_="check")
    op.create_check_constraint(CONSTRAINT, "sources", f"method IN ({_in_list(AFTER)})")


def downgrade() -> None:
    # A GDELT source cannot survive the old constraint. Switched off and
    # re-labelled rather than deleted, as the PSX revision did: articles it
    # collected still point at it.
    op.execute("UPDATE sources SET method = 'HTML', enabled = false WHERE method = 'GDELT'")
    op.drop_constraint(CONSTRAINT, "sources", type_="check")
    op.create_check_constraint(CONSTRAINT, "sources", f"method IN ({_in_list(BEFORE)})")

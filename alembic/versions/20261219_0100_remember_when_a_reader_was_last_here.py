"""Remember when a reader was last here.

Two nullable timestamps on users, for "New since your last visit" in the
feed and on Today (app/users/visits.py). Additive; nothing is backfilled,
so every reader's first visit after this shows nothing as new rather than
everything.

Revision ID: a1b2c3d4e5f7
Revises: f0a1b2c3d4e5
Create Date: 2026-12-19 01:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "a1b2c3d4e5f7"
down_revision: str | None = "f0a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("last_visit_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "users", sa.Column("previous_visit_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("users", "previous_visit_at")
    op.drop_column("users", "last_visit_at")

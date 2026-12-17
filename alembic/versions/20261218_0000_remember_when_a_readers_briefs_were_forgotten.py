"""Remember when a reader's briefs were forgotten.

The matcher drops a reader's cached market and competitive briefs when a
high-urgency story lands on a company they watch or a material they buy
(app/analysis/refresh.py). At most once in six hours per reader; the stamp
is here so a restart cannot reset the clock.

Revision ID: e9f0a1b2c3d4
Revises: d8e9f0a1b2c3
Create Date: 2026-12-18 00:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "e9f0a1b2c3d4"
down_revision: str | None = "d8e9f0a1b2c3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users", sa.Column("briefs_invalidated_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("users", "briefs_invalidated_at")

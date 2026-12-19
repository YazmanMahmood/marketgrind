"""Let a weekly-brief share link be withdrawn.

`users.brief_share_version` goes into each share link's signed purpose;
raising it invalidates every link issued before. `users.brief_shared_at`
records when the newest link was made. Additive; links made before this
were signed without a version and stop working, which only shortens their
seven days.

Revision ID: f2a3b4c5d6e8
Revises: e1f2a3b4c5d7
Create Date: 2026-12-19 12:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "f2a3b4c5d6e8"
down_revision: str | None = "e1f2a3b4c5d7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("brief_share_version", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("users", sa.Column("brief_shared_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "brief_shared_at")
    op.drop_column("users", "brief_share_version")

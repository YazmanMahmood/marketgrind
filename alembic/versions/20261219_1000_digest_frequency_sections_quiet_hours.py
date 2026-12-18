"""Digest frequency, sections and quiet hours.

Five columns on users (app/alerts/schedule.py). Existing readers keep a
daily digest with every section and no quiet hours. Additive.

Revision ID: d0e1f2a3b4c6
Revises: c9d0e1f2a3b5
Create Date: 2026-12-19 10:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d0e1f2a3b4c6"
down_revision: str | None = "c9d0e1f2a3b5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("digest_frequency", sa.String(length=10), nullable=False, server_default="daily"))
    op.add_column("users", sa.Column("digest_weekday", sa.SmallInteger(), nullable=False, server_default="0"))
    op.add_column("users", sa.Column("digest_sections", postgresql.JSONB(), nullable=True))
    op.add_column("users", sa.Column("quiet_start", sa.SmallInteger(), nullable=True))
    op.add_column("users", sa.Column("quiet_end", sa.SmallInteger(), nullable=True))


def downgrade() -> None:
    for column in ("quiet_end", "quiet_start", "digest_sections", "digest_weekday", "digest_frequency"):
        op.drop_column("users", column)

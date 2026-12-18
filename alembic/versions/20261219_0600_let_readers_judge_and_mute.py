"""Let readers judge items and mute what they do not want.

`matches.feedback` and `matches.feedback_at` hold a reader's Useful / Not
relevant verdict on an item. `mutes` holds muted topics, sources and
companies, and rule resets; undo sets `undone_at`. Additive.

Revision ID: f6a7b8c9d0e2
Revises: e5f6a7b8c9d1
Create Date: 2026-12-19 06:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "f6a7b8c9d0e2"
down_revision: str | None = "e5f6a7b8c9d1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("matches", sa.Column("feedback", sa.String(length=20), nullable=True))
    op.add_column("matches", sa.Column("feedback_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "mutes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("value", sa.String(length=200), nullable=False),
        sa.Column("label", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("undone_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("kind IN ('topic', 'source', 'company', 'reset')", name="mute_kind"),
    )
    op.create_index("ix_mutes_user_id", "mutes", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_mutes_user_id", table_name="mutes")
    op.drop_table("mutes")
    op.drop_column("matches", "feedback_at")
    op.drop_column("matches", "feedback")

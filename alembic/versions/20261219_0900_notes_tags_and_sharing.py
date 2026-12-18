"""Notes, tags and sharing.

`matches.tags`, `tracked_companies.reader_note` and `tracked_companies.tags`
hold a team's own notes and labels (app/users/notes.py; item notes use the
existing `matches.note`). `shares` holds an item or company one teammate
shared with another, with a comment. Additive.

Revision ID: c9d0e1f2a3b5
Revises: b8c9d0e1f2a4
Create Date: 2026-12-19 09:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c9d0e1f2a3b5"
down_revision: str | None = "b8c9d0e1f2a4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("matches", sa.Column("tags", postgresql.JSONB(), nullable=True))
    op.add_column("tracked_companies", sa.Column("reader_note", sa.Text(), nullable=True))
    op.add_column("tracked_companies", sa.Column("tags", postgresql.JSONB(), nullable=True))
    op.create_table(
        "shares",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("from_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("from_email", sa.String(length=320), nullable=False),
        sa.Column("to_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("article_id", sa.Integer(), sa.ForeignKey("articles.id", ondelete="CASCADE"), nullable=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("tracked_companies.id", ondelete="CASCADE"), nullable=True),
        sa.Column("comment", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_shares_to_id", "shares", ["to_id"])


def downgrade() -> None:
    op.drop_index("ix_shares_to_id", table_name="shares")
    op.drop_table("shares")
    op.drop_column("tracked_companies", "tags")
    op.drop_column("tracked_companies", "reader_note")
    op.drop_column("matches", "tags")

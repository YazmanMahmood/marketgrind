"""Match open tenders to a business and remind before they close.

Open tenders go into the existing `tenders` table (app/tenders.py) with
the closing date the buyer published. `tender_matches` records which
business each matched, on which term, and the 7-day and 2-day reminders.
Additive.

Revision ID: b8c9d0e1f2a4
Revises: a7b8c9d0e1f3
Create Date: 2026-12-19 08:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "b8c9d0e1f2a4"
down_revision: str | None = "a7b8c9d0e1f3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tender_matches",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tender_id", sa.Integer(), sa.ForeignKey("tenders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("matched_term", sa.String(length=120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("watching", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("reminded_7_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reminded_2_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("user_id", "tender_id", name="uq_tender_match"),
    )
    op.create_index("ix_tender_matches_user_id", "tender_matches", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_tender_matches_user_id", table_name="tender_matches")
    op.drop_table("tender_matches")

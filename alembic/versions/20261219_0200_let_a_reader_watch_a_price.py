"""Let a reader watch a price.

One table, `price_watches`: a commodity as the facts ledger names it, the
unit the reader saw, above or below, a threshold, and when and on which
verified figure it fired (app/users/price_watches.py). Additive.

Revision ID: b2c3d4e5f6a8
Revises: a1b2c3d4e5f7
Create Date: 2026-12-19 02:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "b2c3d4e5f6a8"
down_revision: str | None = "a1b2c3d4e5f7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "price_watches",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("commodity", sa.String(length=80), nullable=False),
        sa.Column("unit", sa.String(length=40), nullable=True),
        sa.Column("direction", sa.String(length=5), nullable=False),
        sa.Column("threshold", sa.Numeric(18, 4), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("triggered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("triggered_value", sa.Numeric(18, 4), nullable=True),
        sa.Column(
            "triggered_fact_id", sa.Integer(),
            sa.ForeignKey("extracted_facts.id", ondelete="SET NULL"), nullable=True,
        ),
        sa.CheckConstraint("direction IN ('above', 'below')", name="price_watch_direction"),
    )
    op.create_index("ix_price_watches_user_id", "price_watches", ["user_id"])
    op.create_index("ix_price_watches_commodity", "price_watches", ["commodity"])


def downgrade() -> None:
    op.drop_index("ix_price_watches_commodity", table_name="price_watches")
    op.drop_index("ix_price_watches_user_id", table_name="price_watches")
    op.drop_table("price_watches")

"""Add business_dependencies: what a business says it depends on.

"What you depend on" showed a Lahore construction company cement and diesel.
Not because the dependency list was short -- it already held seventeen
entries -- but because the panel rendered only commodities we happened to
hold a price for. Fifteen of seventeen were invisible, there was no way to
tell "no price yet" from "not a dependency", and no way to correct either.

This table is the list itself: seeded from the industry catalogue, then owned
by the business. A removed row is kept with `enabled = False` rather than
deleted, because deleting it would let the industry default reappear at the
next seeding, and a dependency somebody has dismissed coming back is how a
product teaches people it is not listening.

`source` records where a row came from, so the interface can say "we suggested
this" without implying the owner agreed to it.

Revision ID: f71d3a26c8e4
Revises: e48b1c7f2a95
Create Date: 2026-12-06 04:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f71d3a26c8e4"
down_revision: str | None = "e48b1c7f2a95"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "business_dependencies",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("category", sa.String(length=20), nullable=False, server_default="material"),
        sa.Column("unit", sa.String(length=40), nullable=True),
        sa.Column("source", sa.String(length=20), nullable=False, server_default="industry"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"],
            name=op.f("fk_business_dependencies_user_id_users"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_business_dependencies")),
        sa.UniqueConstraint("user_id", "slug", name="uq_business_dependency"),
    )
    op.create_index("ix_business_dependencies_user_id", "business_dependencies", ["user_id"])
    op.create_index("ix_business_dependencies_enabled", "business_dependencies", ["enabled"])
    op.create_index(
        "ix_business_dependencies_created_at", "business_dependencies", ["created_at"]
    )

    # The price series behind a dependency is read from extracted_facts by
    # commodity over a date window. That query had no index to work with.
    op.create_index(
        "ix_extracted_facts_commodity_date",
        "extracted_facts",
        ["commodity", "effective_date"],
    )


def downgrade() -> None:
    op.drop_index("ix_extracted_facts_commodity_date", table_name="extracted_facts")
    op.drop_table("business_dependencies")

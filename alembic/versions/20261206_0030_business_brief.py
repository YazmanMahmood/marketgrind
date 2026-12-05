"""Add business_briefs: the model's reading of a business, awaiting review.

The brief's rule for AI-generated profiles is explicit -- show it to the user
for review and correction, do not silently assume it is correct -- and this
table is how that is enforced rather than hoped for.

Nothing here affects what a user is sent. Matching reads
`business_profiles.monitoring_keywords` and `main_materials`, which are
columns a person owns. A brief's suggestions reach those only when somebody
presses Accept, and `reviewed_at` records that they did. An unreviewed brief
that is wrong therefore costs the reader nothing, which is the property worth
having.

One row per user: a regenerated brief replaces the previous one, because a
history of drafts nobody reviewed is not worth keeping.

Revision ID: d25a9f61b4c8
Revises: c17f4b8e35a2
Create Date: 2026-12-06 00:30:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import Text  # noqa: F401  (alembic renders JSONB with a bare Text())
from sqlalchemy.dialects import postgresql

revision: str = "d25a9f61b4c8"
down_revision: str | None = "c17f4b8e35a2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "business_briefs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("sub_industry", sa.String(length=120), nullable=True),
        sa.Column("business_model", sa.String(length=200), nullable=True),
        sa.Column("dependencies", postgresql.JSONB(astext_type=Text()), nullable=True),
        sa.Column("commodities", postgresql.JSONB(astext_type=Text()), nullable=True),
        sa.Column("keywords", postgresql.JSONB(astext_type=Text()), nullable=True),
        sa.Column("risks", postgresql.JSONB(astext_type=Text()), nullable=True),
        sa.Column("opportunities", postgresql.JSONB(astext_type=Text()), nullable=True),
        sa.Column("model", sa.String(length=120), nullable=True),
        sa.Column("charter_version", sa.String(length=20), nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("accepted", postgresql.JSONB(astext_type=Text()), nullable=True),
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
            name=op.f("fk_business_briefs_user_id_users"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_business_briefs")),
        sa.UniqueConstraint("user_id", name=op.f("uq_business_briefs_user_id")),
    )
    op.create_index(
        "ix_business_briefs_created_at", "business_briefs", ["created_at"]
    )


def downgrade() -> None:
    op.drop_table("business_briefs")

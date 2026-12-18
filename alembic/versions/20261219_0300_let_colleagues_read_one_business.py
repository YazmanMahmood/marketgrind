"""Let colleagues read one business.

`users.business_owner_id` and `users.team_role` make an account a member of
another's business (app/users/teams.py). `team_invites` holds one-time
invitation links by their hash; `profile_audit` records who changed the
business. Additive; nothing is backfilled.

Revision ID: c3d4e5f6a7b9
Revises: b2c3d4e5f6a8
Create Date: 2026-12-19 03:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c3d4e5f6a7b9"
down_revision: str | None = "b2c3d4e5f6a8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("business_owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("ix_users_business_owner_id", "users", ["business_owner_id"])
    op.add_column("users", sa.Column("team_role", sa.String(length=10), nullable=True))

    op.create_table(
        "team_invites",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("accepted_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("ix_team_invites_owner_id", "team_invites", ["owner_id"])

    op.create_table(
        "profile_audit",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("actor_email", sa.String(length=320), nullable=False),
        sa.Column("action", sa.String(length=60), nullable=False),
        sa.Column("detail", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_profile_audit_owner_id", "profile_audit", ["owner_id"])


def downgrade() -> None:
    op.drop_index("ix_profile_audit_owner_id", table_name="profile_audit")
    op.drop_table("profile_audit")
    op.drop_index("ix_team_invites_owner_id", table_name="team_invites")
    op.drop_table("team_invites")
    op.drop_column("users", "team_role")
    op.drop_index("ix_users_business_owner_id", table_name="users")
    op.drop_column("users", "business_owner_id")

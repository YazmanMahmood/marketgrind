"""Add social_posts, and the platform's own id for an account.

Step 5 of §5: what a verified account actually published. One row is one
post, collected through a platform's own API and never by any other means.

`platform_account_id` goes on the profile because a handle belongs to its
owner and can be changed, while a channel id cannot. Keying collection on
the id is both more correct and cheaper -- on YouTube it turns a two-unit
pass into a one-unit one, every time after the first.

Metrics are nullable on purpose. Platforms differ in what they expose, and
a missing view count is missing rather than zero; a chart that cannot tell
those apart is a chart that lies.

Revision ID: d8a37f61e204
Revises: c7e1b4820f35
Create Date: 2026-12-07 17:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d8a37f61e204"
down_revision: str | None = "c7e1b4820f35"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "company_social_profiles",
        sa.Column("platform_account_id", sa.String(length=120), nullable=True),
    )

    op.create_table(
        "social_posts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("profile_id", sa.Integer(), nullable=False),
        sa.Column("platform_post_id", sa.String(length=120), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("view_count", sa.Integer(), nullable=True),
        sa.Column("like_count", sa.Integer(), nullable=True),
        sa.Column("comment_count", sa.Integer(), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("analysed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["profile_id"],
            ["company_social_profiles.id"],
            name=op.f("fk_social_posts_profile_id_company_social_profiles"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_social_posts")),
        # Collection runs on a schedule and passes overlap. The second one
        # has to update rather than duplicate.
        sa.UniqueConstraint(
            "profile_id", "platform_post_id", name="uq_social_post_identity"
        ),
    )
    op.create_index(op.f("ix_social_posts_profile_id"), "social_posts", ["profile_id"])
    op.create_index(
        "ix_social_posts_published", "social_posts", ["profile_id", "published_at"]
    )
    # TimestampMixin indexes created_at on every table that uses it. Left out
    # of the previous migration by hand and caught only by comparing the ORM
    # against a real database, which is now the habit.
    op.create_index(op.f("ix_social_posts_created_at"), "social_posts", ["created_at"])


def downgrade() -> None:
    op.drop_index(op.f("ix_social_posts_created_at"), table_name="social_posts")
    op.drop_index("ix_social_posts_published", table_name="social_posts")
    op.drop_index(op.f("ix_social_posts_profile_id"), table_name="social_posts")
    op.drop_table("social_posts")
    op.drop_column("company_social_profiles", "platform_account_id")

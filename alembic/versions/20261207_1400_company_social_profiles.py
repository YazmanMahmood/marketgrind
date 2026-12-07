"""Add company_social_profiles: accounts a company has declared as its own.

The first half of §5. One row is one account on one platform belonging to
one watched company, with the page on the company's own website that linked
it.

`evidence_url` is where the claim comes from, and is the reason a reader can
check our working rather than take our word. Nothing writes a DECLARED row
without one.

Nothing has been collected from any of these pages. This table records which
accounts exist and that they are genuinely the company's; reading what they
publish is a separate job, and four of the five platforms have no lawful way
to do it. See app/social/platforms.py.

Revision ID: c7e1b4820f35
Revises: b6c04e9173da
Create Date: 2026-12-07 14:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c7e1b4820f35"
down_revision: str | None = "b6c04e9173da"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "company_social_profiles",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("tracked_company_id", sa.Integer(), nullable=False),
        sa.Column(
            "platform",
            sa.Enum(
                "FACEBOOK", "INSTAGRAM", "LINKEDIN", "X", "YOUTUBE",
                name="social_platform", native_enum=False,
                create_constraint=True, length=40,
            ),
            nullable=False,
        ),
        sa.Column("handle", sa.String(length=120), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column(
            "verification",
            sa.Enum(
                "DECLARED", "UNVERIFIED", "REJECTED",
                name="social_verification", native_enum=False,
                create_constraint=True, length=40,
            ),
            nullable=False,
        ),
        sa.Column("evidence_url", sa.Text(), nullable=True),
        sa.Column("evidence_note", sa.Text(), nullable=True),
        sa.Column("confidence", sa.Numeric(precision=4, scale=3), nullable=True),
        sa.Column("discovered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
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
            ["tracked_company_id"],
            ["tracked_companies.id"],
            name=op.f("fk_company_social_profiles_tracked_company_id_tracked_companies"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_company_social_profiles")),
        # The same page linked from a header and again from a footer is one
        # account, not two.
        sa.UniqueConstraint(
            "tracked_company_id", "platform", "handle",
            name="uq_company_social_account",
        ),
    )
    op.create_index(
        op.f("ix_company_social_profiles_tracked_company_id"),
        "company_social_profiles",
        ["tracked_company_id"],
    )
    op.create_index(
        "ix_company_social_profiles_platform",
        "company_social_profiles",
        ["platform"],
    )
    op.create_index(
        op.f("ix_company_social_profiles_verification"),
        "company_social_profiles",
        ["verification"],
    )
    # TimestampMixin indexes created_at on every table that uses it. Easy to
    # leave out of a hand-written migration and invisible until something
    # compares the model against the database -- which is how the missing
    # stories foreign key was found one revision ago.
    op.create_index(
        op.f("ix_company_social_profiles_created_at"),
        "company_social_profiles",
        ["created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_company_social_profiles_created_at"),
        table_name="company_social_profiles",
    )
    op.drop_index(
        op.f("ix_company_social_profiles_verification"),
        table_name="company_social_profiles",
    )
    op.drop_index(
        "ix_company_social_profiles_platform", table_name="company_social_profiles"
    )
    op.drop_index(
        op.f("ix_company_social_profiles_tracked_company_id"),
        table_name="company_social_profiles",
    )
    op.drop_table("company_social_profiles")

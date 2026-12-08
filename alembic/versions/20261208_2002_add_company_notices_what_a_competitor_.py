"""Add company_notices: what a competitor says on its own front page

A courier that suspends service in fourteen towns says so in a banner on its
homepage, hours before a newspaper carries it and usually before none ever
does. Newsroom collection reads press feeds and social collection reads a
platform API; neither can see a banner.

Its own table rather than a nullable `article_id` on `company_developments`,
following `social_findings`: a development is defined by having an article
behind it, and loosening that to admit a second kind of source would weaken
the guarantee for the first.

`first_seen_at` / `last_seen_at` / `gone_at` are the shape that matters. A
notice is not an event at an instant but a condition that lasts, and a
disruption that has ended is as worth knowing as one that has begun.

Autogenerate also proposed dropping server defaults from ten columns across
`articles`, `business_dependencies`, `company_developments` and
`tracked_companies`. That is pre-existing drift between the models and the
database and has nothing to do with this change, so it is deliberately not
here -- a migration that quietly alters four unrelated tables is one nobody
can review. It is worth fixing on its own, with its own revision.

Revision ID: cf6e8eac2256
Revises: f4c0a9e31b7d
Created: 2026-12-08 20:02:07.210023+05:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "cf6e8eac2256"
down_revision: str | None = "f4c0a9e31b7d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "company_notices",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("tracked_company_id", sa.Integer(), nullable=False),
        # The page it was found on, so the claim can be checked.
        sa.Column("url", sa.Text(), nullable=False),
        # Their wording, never ours. No model writes this column.
        sa.Column("text", sa.Text(), nullable=False),
        # sha256 of the normalised text. What makes a daily pass idempotent:
        # the same banner tomorrow is the same notice, not a new one.
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        # Set the first time a pass does not find it. Null while still up.
        sa.Column("gone_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tracked_company_id"],
            ["tracked_companies.id"],
            name=op.f("fk_company_notices_tracked_company_id_tracked_companies"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_company_notices")),
        # One row per notice per company. The database enforces what the
        # fingerprint is for, rather than trusting the collector to check.
        sa.UniqueConstraint(
            "tracked_company_id", "fingerprint", name="uq_company_notice_text"
        ),
    )
    op.create_index(
        op.f("ix_company_notices_created_at"),
        "company_notices",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        "ix_company_notices_seen",
        "company_notices",
        ["tracked_company_id", "last_seen_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_company_notices_tracked_company_id"),
        "company_notices",
        ["tracked_company_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_company_notices_tracked_company_id"), table_name="company_notices"
    )
    op.drop_index("ix_company_notices_seen", table_name="company_notices")
    op.drop_index(op.f("ix_company_notices_created_at"), table_name="company_notices")
    op.drop_table("company_notices")

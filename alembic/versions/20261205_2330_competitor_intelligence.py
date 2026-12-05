"""Competitor intelligence: watch status, relationship, and developments.

`tracked_companies` was a watchlist: a name and a mention counter. It becomes
the record of who a business watches and why, and `company_developments` is
what those companies were reported to have done.

Two constraints in this migration carry the feature's honesty, and both are
structural rather than conventional:

`company_developments.article_id` is NOT NULL. A development with no article
behind it cannot be written at all. That is a stronger guarantee than any
instruction in a prompt, and it is what makes "every factual claim has a
source" true of the schema rather than of our intentions.

`tracked_companies.status` defaults to CONFIRMED for every existing row --
they were all added by a person, which is what confirmed means -- while a name
the model proposes arrives as SUGGESTED. A suggestion is a question we are
asking, not a competitor: it is never counted, never matched and never shown
as a claim until somebody agrees.

Revision ID: c17f4b8e35a2
Revises: b94e2d7a1c63
Create Date: 2026-12-05 23:30:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c17f4b8e35a2"
down_revision: str | None = "b94e2d7a1c63"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RELATIONSHIPS = ("COMPETITOR", "CUSTOMER", "SUPPLIER", "OTHER")
STATUSES = ("SUGGESTED", "CONFIRMED", "REJECTED")
KINDS = (
    "PROJECT", "EXPANSION", "PRODUCT", "PRICING", "HIRING",
    "PARTNERSHIP", "FINANCIAL", "REGULATORY", "OTHER",
)
VERIFICATIONS = ("REPORTED", "ASSESSED")


def _in(values: Sequence[str]) -> str:
    return ", ".join(f"'{value}'" for value in values)


def upgrade() -> None:
    op.add_column(
        "tracked_companies",
        sa.Column(
            "relationship_type", sa.String(length=40),
            nullable=False, server_default="COMPETITOR",
        ),
    )
    op.add_column(
        "tracked_companies",
        sa.Column("status", sa.String(length=40), nullable=False, server_default="CONFIRMED"),
    )
    op.add_column("tracked_companies", sa.Column("suggestion_note", sa.Text()))
    op.add_column(
        "tracked_companies", sa.Column("decided_at", sa.DateTime(timezone=True))
    )
    op.add_column("tracked_companies", sa.Column("website", sa.String(length=300)))
    op.add_column("tracked_companies", sa.Column("sector", sa.String(length=120)))
    op.add_column("tracked_companies", sa.Column("head_office", sa.String(length=120)))
    op.add_column("tracked_companies", sa.Column("notes", sa.Text()))

    op.create_check_constraint(
        "company_relationship", "tracked_companies",
        f"relationship_type IN ({_in(RELATIONSHIPS)})",
    )
    op.create_check_constraint(
        "watch_status", "tracked_companies", f"status IN ({_in(STATUSES)})"
    )
    op.create_index("ix_tracked_companies_status", "tracked_companies", ["status"])

    op.create_table(
        "company_developments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("tracked_company_id", sa.Integer(), nullable=False),
        # Not nullable: see the docstring. This is the guarantee.
        sa.Column("article_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column(
            "verification", sa.String(length=40), nullable=False, server_default="REPORTED"
        ),
        sa.Column("headline", sa.String(length=300), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=True),
        sa.Column("location", sa.String(length=120), nullable=True),
        sa.Column("occurred_on", sa.Date(), nullable=True),
        sa.Column("amount", sa.Numeric(precision=18, scale=2), nullable=True),
        sa.Column("amount_unit", sa.String(length=40), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tracked_company_id"], ["tracked_companies.id"],
            name=op.f("fk_company_developments_tracked_company_id_tracked_companies"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["article_id"], ["articles.id"],
            name=op.f("fk_company_developments_article_id_articles"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_company_developments")),
        sa.UniqueConstraint(
            "tracked_company_id", "article_id", "kind", name="uq_development_scope"
        ),
        sa.CheckConstraint(f"kind IN ({_in(KINDS)})", name=op.f("ck_company_developments_development_kind")),
        sa.CheckConstraint(
            f"verification IN ({_in(VERIFICATIONS)})",
            name=op.f("ck_company_developments_development_verification"),
        ),
    )
    op.create_index(
        "ix_company_developments_timeline", "company_developments",
        ["tracked_company_id", "occurred_on"],
    )
    op.create_index(
        "ix_company_developments_article_id", "company_developments", ["article_id"]
    )
    op.create_index(
        "ix_company_developments_tracked_company_id", "company_developments",
        ["tracked_company_id"],
    )
    op.create_index("ix_company_developments_kind", "company_developments", ["kind"])
    op.create_index(
        "ix_company_developments_created_at", "company_developments", ["created_at"]
    )


def downgrade() -> None:
    op.drop_table("company_developments")
    op.drop_index("ix_tracked_companies_status", table_name="tracked_companies")
    op.drop_constraint("watch_status", "tracked_companies", type_="check")
    op.drop_constraint("company_relationship", "tracked_companies", type_="check")
    for column in (
        "notes", "head_office", "sector", "website",
        "decided_at", "suggestion_note", "status", "relationship_type",
    ):
        op.drop_column("tracked_companies", column)

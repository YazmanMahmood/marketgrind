"""Count web searches, and let a suggestion be verified.

Two things for evidence-based competitor discovery (app/competitors/search.py):

  search_credits: one row per (provider, month, reader) with the credits
  spent, summed for the installation's monthly figure. The provider's free
  plan is a thousand a month; the ledger is what keeps discovery under it.

  A third evidence level, VERIFIED: the company's own homepage was fetched
  and names it, and evidence_url is the page that did. OBSERVED (named in
  an article we hold) and UNVERIFIED (the model's recall) are unchanged.

Revision ID: b6c7d8e9f0a1
Revises: a5b6c7d8e9f0
Create Date: 2026-12-17 21:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "b6c7d8e9f0a1"
down_revision: str | None = "a5b6c7d8e9f0"
branch_labels = None
depends_on = None

CONSTRAINT = "competitor_evidence"
BEFORE = ("OBSERVED", "UNVERIFIED")
AFTER = (*BEFORE, "VERIFIED")


def _in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


def upgrade() -> None:
    op.create_table(
        "search_credits",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("period", sa.String(length=7), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_search_credits_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_search_credits")),
        sa.UniqueConstraint(
            "provider", "period", "user_id", name=op.f("uq_search_credits_provider_period_user_id")
        ),
    )
    op.create_index("ix_search_credits_created_at", "search_credits", ["created_at"])
    op.create_index("ix_search_credits_period", "search_credits", ["period"])

    op.drop_constraint(CONSTRAINT, "tracked_companies", type_="check")
    op.create_check_constraint(
        CONSTRAINT, "tracked_companies", f"evidence_level IN ({_in(AFTER)})"
    )


def downgrade() -> None:
    # A verified suggestion becomes an unverified one: the homepage proof is
    # kept in evidence_url either way, only the label is lost.
    op.execute(
        "UPDATE tracked_companies SET evidence_level = 'UNVERIFIED' "
        "WHERE evidence_level = 'VERIFIED'"
    )
    op.drop_constraint(CONSTRAINT, "tracked_companies", type_="check")
    op.create_check_constraint(
        CONSTRAINT, "tracked_companies", f"evidence_level IN ({_in(BEFORE)})"
    )
    op.drop_index("ix_search_credits_period", table_name="search_credits")
    op.drop_index("ix_search_credits_created_at", table_name="search_credits")
    op.drop_table("search_credits")

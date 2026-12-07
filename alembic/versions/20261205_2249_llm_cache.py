"""An answer we already paid for, keyed by the exact question.

Only the one table. Autogenerate also offered to drop every server default
and the `extracted_facts` commodity index, which are differences between how
the models declare defaults and how the database stores them rather than
changes anybody made -- applying them would have quietly undone the previous
migration.

Revision ID: d925eb370186
Revises: f71d3a26c8e4
Created: 2026-12-05 22:49:08.231439+05:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d925eb370186"
down_revision: str | None = "f71d3a26c8e4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "llm_cache",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("task", sa.String(length=60), nullable=False),
        sa.Column("prompt_key", sa.String(length=64), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("model", sa.String(length=100), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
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
            ["user_id"],
            ["users.id"],
            name=op.f("fk_llm_cache_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_llm_cache")),
    )
    op.create_index(op.f("ix_llm_cache_created_at"), "llm_cache", ["created_at"])
    op.create_index(op.f("ix_llm_cache_expires_at"), "llm_cache", ["expires_at"])
    op.create_index(op.f("ix_llm_cache_user_id"), "llm_cache", ["user_id"])
    # The lookup. Unique, because two answers to the same question is a bug
    # rather than a choice between them.
    op.create_index(
        "uq_llm_cache_question",
        "llm_cache",
        ["user_id", "task", "prompt_key"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_llm_cache_question", table_name="llm_cache")
    op.drop_index(op.f("ix_llm_cache_user_id"), table_name="llm_cache")
    op.drop_index(op.f("ix_llm_cache_expires_at"), table_name="llm_cache")
    op.drop_index(op.f("ix_llm_cache_created_at"), table_name="llm_cache")
    op.drop_table("llm_cache")

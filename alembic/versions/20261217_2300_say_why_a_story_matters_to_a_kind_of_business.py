"""Say why a story matters to a kind of business.

One short reading per (story, segment), where a segment is a hash of
industry, business type and country -- the three things the model is told
about a business and nothing more. Every business in a segment shares the
row, which is what makes it one call rather than one per reader. An empty
`why_it_matters` is a stored answer of "nothing useful to say" and stops
the question being asked again. See app/analysis/implications.py.

Revision ID: d8e9f0a1b2c3
Revises: c7d8e9f0a1b2
Create Date: 2026-12-17 23:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d8e9f0a1b2c3"
down_revision: str | None = "c7d8e9f0a1b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "article_implications",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("story_id", sa.Integer(), nullable=False),
        sa.Column("segment_key", sa.String(length=64), nullable=False),
        sa.Column("industry", sa.String(length=80), nullable=False),
        sa.Column("business_type", sa.String(length=40), nullable=True),
        sa.Column("country", sa.String(length=2), nullable=False),
        sa.Column("why_it_matters", sa.Text(), nullable=True),
        sa.Column("what_to_watch", sa.Text(), nullable=True),
        sa.Column("suggested_actions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("basis", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("confidence", sa.String(length=10), nullable=False, server_default="low"),
        sa.Column("model", sa.String(length=80), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["story_id"], ["stories.id"],
            name=op.f("fk_article_implications_story_id_stories"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_article_implications")),
        sa.UniqueConstraint(
            "story_id", "segment_key", name=op.f("uq_article_implications_story_id_segment_key")
        ),
    )
    op.create_index(
        "ix_article_implications_segment_key", "article_implications", ["segment_key"]
    )


def downgrade() -> None:
    op.drop_index("ix_article_implications_segment_key", table_name="article_implications")
    op.drop_table("article_implications")

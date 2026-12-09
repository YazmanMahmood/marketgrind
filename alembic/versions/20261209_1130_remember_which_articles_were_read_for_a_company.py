"""Remember which articles were read for a company

`company_developments` records what an article said a watched company did.
It has no way to record that an article said nothing -- and most articles
that name a company say nothing about what it did. With only that table to
consult, every such article looked unread on every pass, and the worker
sent the same quiet article back to the model every fifteen minutes for as
long as it stayed in the window.

A row here means the model has answered for this company and this article,
whatever it answered. A failed call writes nothing, so a rate-limited
minute does not retire an article for good. Nothing a reader sees comes
from this table; it only decides what we do not ask twice.

Its own table rather than a nullable sentinel row in `company_developments`:
that table's whole guarantee is that every row has an article and a sentence
behind it, and a "nothing here" row would be the first without one.

Composite key, no surrogate id. The pair is the identity and the only thing
anybody looks it up by. Both halves cascade: an article or a company that
is deleted takes its reading record with it.

Revision ID: 9e4a7c2d5b18
Revises: 7b3d1f9ac4e2
Created: 2026-12-09 11:30:00.000000+05:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9e4a7c2d5b18"
down_revision: str | None = "7b3d1f9ac4e2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "company_article_reads",
        sa.Column("tracked_company_id", sa.Integer(), nullable=False),
        sa.Column("article_id", sa.Integer(), nullable=False),
        # When the model answered. Not a created_at: the row is the record of
        # one event and there is nothing to update on it.
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["article_id"],
            ["articles.id"],
            name=op.f("fk_company_article_reads_article_id_articles"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tracked_company_id"],
            ["tracked_companies.id"],
            name=op.f("fk_company_article_reads_tracked_company_id_tracked_companies"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "tracked_company_id", "article_id", name=op.f("pk_company_article_reads")
        ),
    )
    # The primary key already serves lookups by company. This one serves the
    # cascade from `articles`, which would otherwise scan the table for every
    # article deleted.
    op.create_index(
        op.f("ix_company_article_reads_article_id"),
        "company_article_reads",
        ["article_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_company_article_reads_article_id"), table_name="company_article_reads"
    )
    op.drop_table("company_article_reads")

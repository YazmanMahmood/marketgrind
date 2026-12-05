"""Add articles.match_attempted_at and the email suppression columns.

Phase 6 needs two things the schema did not have.

`articles.match_attempted_at` records when matching last looked at an
article. It is set even when the article matched nobody, so a second pass does
not redo the work -- "nobody wanted this" is a conclusion, not a gap.

`users.email_suppressed_at` and `users.email_suppressed_reason` are the one
switch that stops us emailing somebody, whatever the reason: they
unsubscribed, the address hard-bounced, they reported us as spam. One
mechanism rather than three flags, because this is the check that must never
be forgotten in the send path.

Both nullable with no backfill: null is correct for every existing row.

Revision ID: e5c1a8f93b27
Revises: d7b2c4e81a35
Create Date: 2026-12-05 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import Text  # noqa: F401  (alembic renders JSONB with a bare Text())

revision: str = "e5c1a8f93b27"
down_revision: str | None = "d7b2c4e81a35"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "articles",
        sa.Column("match_attempted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_articles_match_attempted_at", "articles", ["match_attempted_at"], unique=False
    )

    op.add_column(
        "users", sa.Column("email_suppressed_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "users", sa.Column("email_suppressed_reason", sa.String(length=40), nullable=True)
    )
    op.create_index(
        "ix_users_email_suppressed_at", "users", ["email_suppressed_at"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_users_email_suppressed_at", table_name="users")
    op.drop_column("users", "email_suppressed_reason")
    op.drop_column("users", "email_suppressed_at")
    op.drop_index("ix_articles_match_attempted_at", table_name="articles")
    op.drop_column("articles", "match_attempted_at")

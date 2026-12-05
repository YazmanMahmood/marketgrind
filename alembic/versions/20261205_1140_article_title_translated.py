"""Add articles.title_translated.

Phase 3 introduces translation, and a translated article needs somewhere to
put its English headline. It goes beside the original rather than over it: the
original is what the publisher wrote and what the link leads to, and an admin
judging Urdu translation quality has to be able to see both.

Nullable, with no backfill. Every article collected so far came from an
English source, so null is the correct value for all of them -- it means "no
translation was needed", which is exactly true.

Revision ID: c3a9f1b7e204
Revises: b1d4e7c92f08
Create Date: 2026-12-05 11:40:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import Text  # noqa: F401  (alembic renders JSONB with a bare Text())

revision: str = "c3a9f1b7e204"
down_revision: str | None = "b1d4e7c92f08"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("articles", sa.Column("title_translated", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("articles", "title_translated")

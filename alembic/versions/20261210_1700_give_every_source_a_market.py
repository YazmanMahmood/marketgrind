"""Give every source a market.

The Gulf markets are launched, each on a verified feed, and a reader must
be matched only against articles from their own market. That needs the
source to say which market it reports on. Every existing source is
Pakistani, which the server default records without touching a row.

Revision ID: d2e3f4a5b6c7
Revises: c1d2e3f4a5b6
Create Date: 2026-12-10 17:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "d2e3f4a5b6c7"
down_revision: str | None = "c1d2e3f4a5b6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sources",
        sa.Column("country", sa.String(length=2), nullable=False, server_default="PK"),
    )
    op.create_index("ix_sources_country", "sources", ["country"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_sources_country", table_name="sources")
    op.drop_column("sources", "country")

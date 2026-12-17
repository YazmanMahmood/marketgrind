"""Remember what a feed last answered.

Sixty-odd feeds polled every quarter hour is a few thousand downloads a
day of documents that have not changed since the last one. HTTP has had
the answer since 1997: send the validators the server gave us last time
(`ETag`, `Last-Modified`) and let it answer 304 with no body. The source
row keeps the two validators; the fetch log records which answers were a
304, so the admin page can show how much of the polling is now free.

Revision ID: f4a5b6c7d8e9
Revises: e3f4a5b6c7d8
Create Date: 2026-12-17 19:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "f4a5b6c7d8e9"
down_revision: str | None = "e3f4a5b6c7d8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sources", sa.Column("etag", sa.String(length=255), nullable=True))
    op.add_column("sources", sa.Column("last_modified", sa.String(length=64), nullable=True))
    op.add_column(
        "source_fetch_log",
        sa.Column(
            "not_modified",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )


def downgrade() -> None:
    op.drop_column("source_fetch_log", "not_modified")
    op.drop_column("sources", "last_modified")
    op.drop_column("sources", "etag")

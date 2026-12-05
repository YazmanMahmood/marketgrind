"""Add sources.enabled_override.

Phase 4 gives an admin a switch for each source. Without this column that
switch would set `sources.enabled` -- which `sync_sources` overwrites from
config/sources.yaml on every collection pass, so switching off a misbehaving
publisher would last about fifteen minutes.

Null means "follow the file", which is the correct value for every existing
row: nobody has overridden anything yet.

Revision ID: d7b2c4e81a35
Revises: c3a9f1b7e204
Create Date: 2026-12-05 15:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import Text  # noqa: F401  (alembic renders JSONB with a bare Text())

revision: str = "d7b2c4e81a35"
down_revision: str | None = "c3a9f1b7e204"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sources", sa.Column("enabled_override", sa.Boolean(), nullable=True))


def downgrade() -> None:
    op.drop_column("sources", "enabled_override")

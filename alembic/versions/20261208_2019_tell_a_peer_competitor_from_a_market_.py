"""Tell a peer competitor from a market leader

A six-van courier working three cities and Pakistan Post are both logistics
companies. Only one of them is a company that business wins or loses work
against, and the existing `competitor_type` could not say so: it records
*how* a company competes -- direct, indirect, emerging, substitute -- and is
silent on whether the reader is in the same fight at all. Classing the
national carrier as "direct" was true and useless.

`scale` is that second axis. PEER is who they are actually up against;
MAJOR is a market leader worth knowing about -- their pricing sets the
ceiling, their service failures are somebody's opportunity -- shown apart so
it cannot crowd out the list that matters.

Added with a server default, deliberately. The column is NOT NULL and the
table has rows: without one this migration fails on any database that has
ever had a competitor in it, which is every database except a fresh test
one. Existing rows become UNKNOWN, which is honest -- they were classified
before the distinction existed, and claiming otherwise would put guesses in
front of a reader.

The drift autogenerate also proposed -- dropping server defaults from ten
columns across four tables -- is left out again, for the reason given in
cf6e8eac2256. It is worth its own revision.

Revision ID: 7b3d1f9ac4e2
Revises: cf6e8eac2256
Created: 2026-12-08 20:19:00.000000+05:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7b3d1f9ac4e2"
down_revision: str | None = "cf6e8eac2256"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCALE = sa.Enum(
    "PEER",
    "MAJOR",
    "UNKNOWN",
    name="competitor_scale",
    native_enum=False,
    create_constraint=True,
    length=40,
)


def upgrade() -> None:
    op.add_column(
        "tracked_companies",
        sa.Column("scale", SCALE, nullable=False, server_default="UNKNOWN"),
    )


def downgrade() -> None:
    op.drop_column("tracked_companies", "scale")

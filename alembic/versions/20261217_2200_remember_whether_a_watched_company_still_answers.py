"""Remember whether a watched company still answers.

A weekly pass (app/competitors/verification.py) fetches each confirmed
company's website and records what it found: ok, moved, unreachable, or
answering but no longer naming the company. The streak of unreachable
checks is kept so three in a row can be flagged on the page. The last
mention date already had a column; the pass now writes it.

Revision ID: c7d8e9f0a1b2
Revises: b6c7d8e9f0a1
Create Date: 2026-12-17 22:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "c7d8e9f0a1b2"
down_revision: str | None = "b6c7d8e9f0a1"
branch_labels = None
depends_on = None

STATUSES = ("UNCHECKED", "OK", "MOVED", "UNREACHABLE", "NAME_MISSING")


def _in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


def upgrade() -> None:
    op.add_column(
        "tracked_companies",
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "tracked_companies",
        sa.Column(
            "verification_status", sa.String(length=40), nullable=False, server_default="UNCHECKED"
        ),
    )
    op.add_column(
        "tracked_companies", sa.Column("verification_note", sa.String(length=300), nullable=True)
    )
    op.add_column(
        "tracked_companies",
        sa.Column("unreachable_checks", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_check_constraint(
        "company_verification", "tracked_companies", f"verification_status IN ({_in(STATUSES)})"
    )


def downgrade() -> None:
    op.drop_constraint("company_verification", "tracked_companies", type_="check")
    op.drop_column("tracked_companies", "unreachable_checks")
    op.drop_column("tracked_companies", "verification_note")
    op.drop_column("tracked_companies", "verification_status")
    op.drop_column("tracked_companies", "last_verified_at")

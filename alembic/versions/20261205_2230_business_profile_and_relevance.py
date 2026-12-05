"""Expand the business profile, and widen the match-reason vocabulary.

The problem this closes: `business_profiles.industry` was collected at
registration and then read in exactly one place -- choosing an impact
coefficient. `article_industries` was written by the model on every article
and read by nothing. So two businesses in different trades who followed the
same topics received byte-identical feeds, and the industry question at
sign-up bought the user nothing at all.

Matching can now cite a reader's own trade and their own inputs, which needs
three new values in the `match_reason` vocabulary: INDUSTRY, DEPENDENCY and
KEYWORD.

The profile gains what the product asks a business about and had nowhere to
put: what kind of business it is, what it does in its own words, where it is
based, and the industry-specific operations answers. `operations` is JSONB
because the questions differ per industry and adding one must not mean a
migration -- it is read for context and for keyword matching, never for
arithmetic. Anything a rupee figure rests on keeps its own typed column.

Every column is nullable with no backfill. All of it is optional at sign-up,
and a profile that predates this migration is not incomplete -- it simply has
not been asked yet.

Revision ID: b94e2d7a1c63
Revises: a81c3f6d59e4
Create Date: 2026-12-05 22:30:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import Text  # noqa: F401  (alembic renders JSONB with a bare Text())
from sqlalchemy.dialects import postgresql

revision: str = "b94e2d7a1c63"
down_revision: str | None = "a81c3f6d59e4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Stored as the enum's name, in capitals -- what SQLAlchemy writes into a
#: vocab() column and what the CHECK constraint allows.
MATCH_REASONS_NEW = (
    "TOPIC", "COMPANY", "CITY", "INDUSTRY", "DEPENDENCY", "KEYWORD", "SAVED_SEARCH",
)
MATCH_REASONS_OLD = ("TOPIC", "COMPANY", "CITY", "SAVED_SEARCH")

BUSINESS_TYPES = ("STARTUP", "SMALL", "MEDIUM", "OTHER")


def _in_list(values: Sequence[str]) -> str:
    return ", ".join(f"'{value}'" for value in values)


def upgrade() -> None:
    op.add_column("business_profiles", sa.Column("business_type", sa.String(length=40)))
    op.add_column("business_profiles", sa.Column("description", sa.Text()))
    op.add_column("business_profiles", sa.Column("primary_city", sa.String(length=120)))
    op.add_column("business_profiles", sa.Column("website", sa.String(length=300)))
    op.add_column("business_profiles", sa.Column("registration_no", sa.String(length=80)))
    op.add_column("business_profiles", sa.Column("year_established", sa.SmallInteger()))
    op.add_column("business_profiles", sa.Column("employee_count", sa.Integer()))
    op.add_column(
        "business_profiles",
        sa.Column("operations", postgresql.JSONB(astext_type=Text()), nullable=True),
    )
    op.add_column("business_profiles", sa.Column("monitoring_keywords", sa.Text()))

    op.create_check_constraint(
        "business_type",
        "business_profiles",
        f"business_type IS NULL OR business_type IN ({_in_list(BUSINESS_TYPES)})",
    )
    op.create_index(
        "ix_business_profiles_primary_city", "business_profiles", ["primary_city"]
    )

    # Widen the match reasons so a match can cite a trade or an input.
    op.drop_constraint("match_reason", "matches", type_="check")
    op.create_check_constraint(
        "match_reason", "matches", f"reason IN ({_in_list(MATCH_REASONS_NEW)})"
    )


def downgrade() -> None:
    op.drop_constraint("match_reason", "matches", type_="check")
    # Matches explained by a reason that no longer exists would fail the
    # narrower constraint, and the honest fallback is the weakest reason we
    # have rather than deleting somebody's alert history.
    op.execute(
        "UPDATE matches SET reason = 'TOPIC' "
        "WHERE reason IN ('INDUSTRY', 'DEPENDENCY', 'KEYWORD')"
    )
    op.create_check_constraint(
        "match_reason", "matches", f"reason IN ({_in_list(MATCH_REASONS_OLD)})"
    )

    op.drop_index("ix_business_profiles_primary_city", table_name="business_profiles")
    op.drop_constraint("business_type", "business_profiles", type_="check")
    for column in (
        "monitoring_keywords", "operations", "employee_count", "year_established",
        "registration_no", "website", "primary_city", "description", "business_type",
    ):
        op.drop_column("business_profiles", column)

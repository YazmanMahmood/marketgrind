"""Make the market a business is in a value rather than an assumption.

Pakistan was never stored anywhere. It was implied by a timezone default, by
two profile columns and two estimate columns whose names ended in `_pkr`, and
by an API field called `pkrLow`. Nothing could be set per business, so serving
a second market would have meant a schema migration and a break in the API
contract at the moment of launch -- the worst possible time.

This migration moves that assumption into data:

  business_profiles.country   ISO 3166-1 alpha-2, NOT NULL, default 'PK'
  business_profiles.currency  ISO 4217, NOT NULL, default 'PKR'
  impact_estimates.currency   ISO 4217, NOT NULL, default 'PKR'

and renames the four columns that hard-coded the rupee:

  business_profiles.monthly_revenue_pkr -> monthly_revenue
  business_profiles.borrowings_pkr      -> borrowings
  impact_estimates.impact_low_pkr       -> impact_low_amount
  impact_estimates.impact_high_pkr      -> impact_high_amount

**No data moves.** The renames are `ALTER TABLE ... RENAME COLUMN`, which
Postgres does as a catalogue update, and the new columns carry a server
default so existing rows are PK/PKR without a backfill pass.

**Nothing is converted, because nothing needs converting.** Every figure in
the database today is in rupees and stays in rupees; the only change is that
the rows now say so instead of leaving a reader to infer it from a column
name. A second currency arrives with the first business that has one.

**One visible consequence.** `impact_estimates.profile_snapshot` holds the
profile fields an estimate was computed from, and two of its keys are renamed
with the columns. Stored snapshots therefore no longer match freshly built
ones, so every existing estimate recomputes the next time it is looked at.
That is the staleness check working as designed. The arithmetic is untouched
and FORMULA_VERSION is deliberately not bumped, so each row comes back with
the same numbers it had.

Revision ID: a3f82d14c960
Revises: d925eb370186
Create Date: 2026-12-07 09:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a3f82d14c960"
down_revision: str | None = "d925eb370186"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # -- which market a business is in --------------------------------------
    op.add_column(
        "business_profiles",
        sa.Column("country", sa.String(length=2), nullable=False, server_default="PK"),
    )
    op.add_column(
        "business_profiles",
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="PKR"),
    )
    # "Every business in this country" is the question a second market makes
    # routine: which sources to collect for, whose digests to send.
    op.create_index("ix_business_profiles_country", "business_profiles", ["country"])

    # -- stop the column names naming a currency ----------------------------
    op.alter_column(
        "business_profiles", "monthly_revenue_pkr", new_column_name="monthly_revenue"
    )
    op.alter_column("business_profiles", "borrowings_pkr", new_column_name="borrowings")

    op.add_column(
        "impact_estimates",
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="PKR"),
    )
    op.alter_column(
        "impact_estimates", "impact_low_pkr", new_column_name="impact_low_amount"
    )
    op.alter_column(
        "impact_estimates", "impact_high_pkr", new_column_name="impact_high_amount"
    )


def downgrade() -> None:
    # Reversible without loss as long as every row is still PKR, which is the
    # case while Pakistan is the only launched market. Once a second currency
    # exists this becomes lossy -- a SAR figure would be silently relabelled
    # as rupees -- so refuse rather than corrupt.
    counts = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT count(*) FROM business_profiles WHERE currency <> 'PKR' "
                "UNION ALL "
                "SELECT count(*) FROM impact_estimates WHERE currency <> 'PKR'"
            )
        )
        .scalars()
        .all()
    )
    if any(count > 0 for count in counts):
        raise RuntimeError(
            "Refusing to downgrade: rows exist in a currency other than PKR, "
            "and dropping the currency column would relabel them as rupees. "
            "Convert or remove those rows first."
        )

    op.alter_column(
        "impact_estimates", "impact_high_amount", new_column_name="impact_high_pkr"
    )
    op.alter_column(
        "impact_estimates", "impact_low_amount", new_column_name="impact_low_pkr"
    )
    op.drop_column("impact_estimates", "currency")

    op.alter_column("business_profiles", "borrowings", new_column_name="borrowings_pkr")
    op.alter_column(
        "business_profiles", "monthly_revenue", new_column_name="monthly_revenue_pkr"
    )
    op.drop_index("ix_business_profiles_country", table_name="business_profiles")
    op.drop_column("business_profiles", "currency")
    op.drop_column("business_profiles", "country")

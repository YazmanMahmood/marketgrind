"""Let a business keep its own clock, its own markets, and a price its currency.

Three columns' worth of the international foundations, in one migration
because they ship together and none means much without the others:

- `extracted_facts.currency`: a price read out of an article is in the
  currency of the market the article came from. Until now every fact was
  assumed to be rupees, so a Saudi riyal price showed as "Rs". Backfilled
  from the article's source country through the market table's currencies;
  a source with no country is Pakistani, as the source schema says.

- `business_profiles.timezone`: the zone a business keeps its hours in,
  defaulted from its city at onboarding. Null means "the country's default",
  which the code resolves, so no backfill is needed and a business that
  never chose one keeps following its country.

- `business_markets`: the countries a business sells into or buys from
  beyond its own. The home country is implied by `business_profiles.country`
  and is not repeated here. Matching reads articles from every market in
  the set; money stays in the home currency.

Revision ID: f0a1b2c3d4e5
Revises: e9f0a1b2c3d4
Create Date: 2026-12-18 12:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "f0a1b2c3d4e5"
down_revision: str | None = "e9f0a1b2c3d4"
branch_labels = None
depends_on = None

#: The market table's currencies at the time of this migration, for the
#: backfill. Written out rather than imported from app.countries so the
#: migration means the same thing whenever it is run.
CURRENCY_BY_COUNTRY = {
    "PK": "PKR", "SA": "SAR", "AE": "AED", "QA": "QAR", "OM": "OMR", "KW": "KWD", "BH": "BHD",
}


def upgrade() -> None:
    op.add_column("extracted_facts", sa.Column("currency", sa.String(length=3), nullable=True))
    cases = " ".join(
        f"WHEN sources.country = '{code}' THEN '{currency}'"
        for code, currency in CURRENCY_BY_COUNTRY.items()
    )
    op.execute(
        f"""
        UPDATE extracted_facts
        SET currency = COALESCE(
            (SELECT CASE {cases} ELSE 'PKR' END
             FROM articles JOIN sources ON sources.id = articles.source_id
             WHERE articles.id = extracted_facts.article_id),
            'PKR')
        WHERE currency IS NULL
        """
    )

    op.add_column(
        "business_profiles", sa.Column("timezone", sa.String(length=64), nullable=True)
    )

    op.create_table(
        "business_markets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "profile_id",
            sa.Integer(),
            sa.ForeignKey("business_profiles.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("country", sa.String(length=2), nullable=False),
        sa.UniqueConstraint("profile_id", "country", name="uq_business_markets_profile_country"),
    )
    op.create_index("ix_business_markets_profile_id", "business_markets", ["profile_id"])
    op.create_index("ix_business_markets_country", "business_markets", ["country"])


def downgrade() -> None:
    op.drop_index("ix_business_markets_country", table_name="business_markets")
    op.drop_index("ix_business_markets_profile_id", table_name="business_markets")
    op.drop_table("business_markets")
    op.drop_column("business_profiles", "timezone")
    op.drop_column("extracted_facts", "currency")

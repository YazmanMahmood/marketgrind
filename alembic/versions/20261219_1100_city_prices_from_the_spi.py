"""City prices from the Sensitive Price Indicator.

`city_prices` holds the minimum, average and maximum price of each essential
item in each city, as the Pakistan Bureau of Statistics publishes them
weekly (app/city_prices.py). Additive.

Revision ID: e1f2a3b4c5d7
Revises: d0e1f2a3b4c6
Create Date: 2026-12-19 11:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "e1f2a3b4c5d7"
down_revision: str | None = "d0e1f2a3b4c6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "city_prices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("collected_on", sa.Date(), nullable=False),
        sa.Column("item", sa.String(length=200), nullable=False),
        sa.Column("unit", sa.String(length=40), nullable=False),
        sa.Column("city", sa.String(length=80), nullable=False),
        sa.Column("low", sa.Numeric(14, 2), nullable=False),
        sa.Column("average", sa.Numeric(14, 2), nullable=False),
        sa.Column("high", sa.Numeric(14, 2), nullable=False),
        sa.Column("release_url", sa.String(length=500), nullable=False),
        sa.Column("file_url", sa.String(length=500), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("collected_on", "item", "city", name="uq_city_price"),
    )
    op.create_index("ix_city_prices_collected_on", "city_prices", ["collected_on"])


def downgrade() -> None:
    op.drop_index("ix_city_prices_collected_on", table_name="city_prices")
    op.drop_table("city_prices")

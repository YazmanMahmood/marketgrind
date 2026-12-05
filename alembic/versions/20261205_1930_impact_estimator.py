"""Add business_profiles.borrowings_pkr and seed the impact coefficients.

Phase 8 needs two things the database does not have.

`business_profiles.borrowings_pkr` is what an SBP policy decision multiplies.
Nothing already in the schema stands in for it: a cost mix says what a
business spends, not what it owes. Nullable with no backfill, and the null is
meaningful -- "we have not asked you yet" is a different answer from "you owe
nothing", and the estimator says so rather than assuming zero.

`impact_coefficients` is seeded with the values the code ships with. The list
below is a frozen copy of `app.impact.coefficients.DEFAULTS`, copied for the
same reason the topic seed migration copies the topic list: a migration has to
keep working after the code has moved on. `tests/test_impact.py` asserts the
copy still matches, so it cannot drift unnoticed.

Seeding is not strictly required -- the loader falls back to the Python
defaults for any row that is missing -- but an admin cannot retune a dial that
has no row to edit, and the point of the table is that an admin can.

Revision ID: f3a9d61c47be
Revises: e5c1a8f93b27
Create Date: 2026-12-05 12:30:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f3a9d61c47be"
down_revision: str | None = "e5c1a8f93b27"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# (topic, key, industry, low, high, unit, description, source_note)
#
# A frozen copy of app.impact.coefficients.DEFAULTS. See the docstring.
#
# The topic is written as the enum's *name*, in capitals, because that is what
# SQLAlchemy stores in a `vocab()` column and what the CHECK constraint on this
# table allows. Lowercase slugs here would be rejected by the constraint --
# which is exactly what that constraint is for.
COEFFICIENTS: list[tuple[str, str, str, float, float, str, str, str]] = [
    (
        "OTHER", "cost_to_revenue", "", 0.80, 0.92, "ratio",
        "The share of monthly revenue that is cost rather than margin. Used to "
        "turn a revenue figure into the cost base every percentage below is "
        "applied to.",
        "A working assumption for a small Pakistani business, kept wide. A user "
        "who gives us an exact revenue figure still only gets an assumed cost "
        "base, which is why the assumptions always say so.",
    ),
    (
        "FUEL", "fuel_passthrough", "", 0.45, 0.70, "ratio",
        "The share of a transport and fuel cost line that actually moves with "
        "the pump price. The rest is drivers, depreciation, tolls, tyres and "
        "maintenance, and none of those change on the day OGRA announces.",
        "Working assumption. Raise it for a business that runs its own lorries "
        "and lower it for one that buys freight on long contracts.",
    ),
    (
        "FUEL", "fuel_passthrough", "logistics and transport", 0.60, 0.85, "ratio",
        "As above, for a business whose product *is* the journey. Fuel is a far "
        "larger share of a haulier's cost line than of a factory's.",
        "Working assumption, narrowed for the one industry where the answer is "
        "clearly different.",
    ),
    (
        "EXCHANGE_RATE", "fx_passthrough", "", 0.55, 1.00, "ratio",
        "How much of a rupee move reaches your costs within three months. "
        "Stock already bought, forward cover and fixed-price contracts hold "
        "part of it off; nothing holds all of it off for long.",
        "Working assumption. The top of the range is 1.00 because a business "
        "buying hand to mouth really does feel the whole move.",
    ),
    (
        "INTEREST_RATE_SBP", "rate_passthrough", "", 0.50, 1.00, "ratio",
        "The share of borrowings that reprices with the policy rate. "
        "KIBOR-linked running finance moves at its next reset; fixed-rate and "
        "subsidised facilities do not move at all.",
        "Working assumption. A business whose whole facility is running finance "
        "sits at the top of this range.",
    ),
    (
        "IMPORT_DUTY_CUSTOMS", "duty_coverage", "", 0.15, 0.60, "ratio",
        "The share of what you import that one duty notification plausibly "
        "touches. Wide on purpose: a notification names particular tariff "
        "headings, and if none of them is something you buy, the real answer "
        "is nil.",
        "Working assumption, and the least certain number in this table. The "
        "estimate says so in its assumptions and in its confidence.",
    ),
    (
        "TAX_FBR", "tax_absorbed_share", "", 0.20, 0.60, "ratio",
        "The share of a sales tax rise you end up absorbing rather than passing "
        "on. Charging the full rise is legal and normal; so is keeping the "
        "customer.",
        "Working assumption. A business selling to other businesses on tax "
        "invoices sits at the bottom of this range; one selling to the public "
        "sits nearer the top.",
    ),
    (
        "COMMODITY_PRICES", "material_share", "", 0.15, 0.50, "ratio",
        "The share of your raw-material spend that one named commodity "
        "accounts for. We only use this when the commodity is one you listed in "
        "your profile, so the question is how much of your buying it is, not "
        "whether you buy it at all.",
        "Working assumption. Narrow it per industry once there is a reason to.",
    ),
]


def upgrade() -> None:
    op.add_column(
        "business_profiles",
        sa.Column("borrowings_pkr", sa.Numeric(precision=18, scale=2), nullable=True),
    )

    # A lightweight table definition rather than importing the model: a
    # migration must keep working even after the model has moved on.
    coefficients = sa.table(
        "impact_coefficients",
        sa.column("topic", sa.String),
        sa.column("key", sa.String),
        sa.column("industry", sa.String),
        sa.column("value_low", sa.Numeric),
        sa.column("value_high", sa.Numeric),
        sa.column("unit", sa.String),
        sa.column("description", sa.Text),
        sa.column("source_note", sa.Text),
    )
    op.bulk_insert(
        coefficients,
        [
            {
                "topic": topic,
                "key": key,
                "industry": industry,
                "value_low": low,
                "value_high": high,
                "unit": unit,
                "description": description,
                "source_note": source_note,
            }
            for topic, key, industry, low, high, unit, description, source_note in COEFFICIENTS
        ],
    )


def downgrade() -> None:
    for topic, key, industry, *_ in COEFFICIENTS:
        op.execute(
            sa.text(
                "DELETE FROM impact_coefficients "
                "WHERE topic = :topic AND key = :key AND industry = :industry"
            ).bindparams(topic=topic, key=key, industry=industry)
        )
    op.drop_column("business_profiles", "borrowings_pkr")

"""seed topics

Reference data, not schema, so it gets its own migration. Running
`alembic upgrade head` on an empty database leaves a working system rather than
one that needs a separate seed step remembered.

The topic *list* is fixed in app/models/enums.py and must match these slugs.
What lives here is the presentation and policy that an admin may reasonably
want to change later without a deployment: the label, the colour used for this
topic everywhere in the interface, and whether the impact estimator is allowed
to put rupee figures against it.

Revision ID: b1d4e7c92f08
Revises: a417da3ce443
Created: 2026-12-04 22:35:00+05:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy import Text  # noqa: F401  (alembic renders JSONB with a bare Text())

revision: str = "b1d4e7c92f08"
down_revision: str | None = "a417da3ce443"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# (slug, label, colour, order, quantifiable, description)
#
# Colours follow the brief: fuel orange, exchange rate green, tax blue,
# sanctions red, supply amber. The rest are chosen to stay distinguishable from
# those and from each other, and all are mid-weight tones that hold up on both
# a white and a dark background.
#
# "Quantifiable" marks the topics Phase 8 can compute a money range for. The
# others get a qualitative impact only. This is the honest line: we can reason
# about a fuel price rise against a transport cost share, but not about what a
# SECP circular is worth in rupees.
TOPICS: list[tuple[str, str, str, int, bool, str]] = [
    ("fuel", "Fuel", "#f97316", 1, True,
     "Petrol, diesel and LPG prices, and the fortnightly OGRA revision."),
    ("exchange_rate", "Exchange Rate", "#10b981", 2, True,
     "USD/PKR movement and anything affecting the rupee."),
    ("interest_rate_sbp", "Interest Rate", "#8b5cf6", 3, True,
     "State Bank policy rate decisions and KIBOR."),
    ("tax_fbr", "Tax", "#3b82f6", 4, True,
     "FBR notifications: sales tax, income tax, withholding, filing rules."),
    ("import_duty_customs", "Import Duty", "#06b6d4", 5, True,
     "Customs duty, regulatory duty and import restrictions."),
    ("commodity_prices", "Commodity Prices", "#84cc16", 6, True,
     "Cement, steel, cotton, wheat, sugar, palm oil and other inputs."),
    ("energy_tariffs", "Energy Tariffs", "#eab308", 7, False,
     "Electricity and gas tariffs, NEPRA and OGRA determinations, load shedding."),
    ("supply_disruption", "Supply Disruption", "#f59e0b", 8, False,
     "Port congestion, shipping delays, shortages and import bottlenecks."),
    ("road_closure_protest", "Roads & Protests", "#e11d48", 9, False,
     "Strikes, protests, motorway and highway closures affecting movement."),
    ("sanctions", "Sanctions", "#ef4444", 10, False,
     "Trade restrictions and sanctions that touch Pakistani business."),
    ("regulation_secp", "Regulation", "#6366f1", 11, False,
     "SECP and other regulatory requirements for companies."),
    ("stock_market_psx", "Stock Market", "#14b8a6", 12, False,
     "PSX movement, listed company results and announcements."),
    ("tenders", "Tenders", "#a855f7", 13, False,
     "Public procurement notices from PPRA and the provincial portals."),
    ("other", "Other", "#64748b", 99, False,
     "Relevant to Pakistani business but outside the categories above."),
]


def upgrade() -> None:
    # A lightweight table definition rather than importing the model: a
    # migration must keep working even after the model has moved on.
    topics = sa.table(
        "topics",
        sa.column("slug", sa.String),
        sa.column("label", sa.String),
        sa.column("description", sa.Text),
        sa.column("colour", sa.String),
        sa.column("display_order", sa.Integer),
        sa.column("impact_quantifiable", sa.Boolean),
        sa.column("enabled", sa.Boolean),
    )
    op.bulk_insert(
        topics,
        [
            {
                "slug": slug,
                "label": label,
                "description": description,
                "colour": colour,
                "display_order": order,
                "impact_quantifiable": quantifiable,
                "enabled": True,
            }
            for slug, label, colour, order, quantifiable, description in TOPICS
        ],
    )


def downgrade() -> None:
    slugs = ", ".join(f"'{slug}'" for slug, *_ in TOPICS)
    op.execute(f"DELETE FROM topics WHERE slug IN ({slugs})")  # noqa: S608

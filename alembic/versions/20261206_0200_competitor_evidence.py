"""Give a proposed competitor evidence, a type and a confidence.

The brief's §4 is blunt: *Groq is the analysis engine, not the source of
truth. Do not ask Groq to invent competitor names from memory and present them
as verified businesses. If reliable evidence is unavailable, label the
candidate as unverified.*

The first version of discovery could not obey that, because it had nowhere to
put evidence. It asked the model for names and stored a sentence of reasoning.
This migration adds what a grounded suggestion needs:

`evidence_level` is the load-bearing column. OBSERVED means the company was
named in an article we collected and `evidence_article_id` points at it, so
the reader can open the source. UNVERIFIED means the model proposed the name
from its own knowledge and we hold no record of it -- which is permitted, is
labelled in the interface, and sorts below everything evidenced.

`competitor_type` distinguishes direct, indirect, emerging and substitute,
which the brief asks for and which call for different reactions.

`confidence` is how well the candidate matches the business. It is a match
score, never presented as a probability that the company exists.

Existing rows become UNVERIFIED with type UNKNOWN: they were proposed before
any of this was recorded, and saying so is the honest default. Rows a person
added themselves keep their meaning -- a confirmed company is confirmed
whatever we know about why.

Revision ID: e48b1c7f2a95
Revises: d25a9f61b4c8
Create Date: 2026-12-06 02:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e48b1c7f2a95"
down_revision: str | None = "d25a9f61b4c8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TYPES = ("DIRECT", "INDIRECT", "EMERGING", "SUBSTITUTE", "UNKNOWN")
LEVELS = ("OBSERVED", "UNVERIFIED")


def _in(values: Sequence[str]) -> str:
    return ", ".join(f"'{value}'" for value in values)


def upgrade() -> None:
    op.add_column(
        "tracked_companies",
        sa.Column(
            "competitor_type", sa.String(length=40), nullable=False,
            server_default="UNKNOWN",
        ),
    )
    op.add_column(
        "tracked_companies",
        sa.Column(
            "evidence_level", sa.String(length=40), nullable=False,
            server_default="UNVERIFIED",
        ),
    )
    op.add_column(
        "tracked_companies", sa.Column("evidence_article_id", sa.Integer(), nullable=True)
    )
    op.add_column("tracked_companies", sa.Column("evidence_url", sa.Text(), nullable=True))
    op.add_column(
        "tracked_companies", sa.Column("evidence_snippet", sa.Text(), nullable=True)
    )
    op.add_column(
        "tracked_companies",
        sa.Column("confidence", sa.Numeric(precision=4, scale=3), nullable=True),
    )
    op.add_column("tracked_companies", sa.Column("location", sa.String(length=160), nullable=True))

    op.create_foreign_key(
        op.f("fk_tracked_companies_evidence_article_id_articles"),
        "tracked_companies", "articles", ["evidence_article_id"], ["id"],
        ondelete="SET NULL",
    )
    op.create_check_constraint(
        "competitor_type", "tracked_companies", f"competitor_type IN ({_in(TYPES)})"
    )
    op.create_check_constraint(
        "competitor_evidence", "tracked_companies", f"evidence_level IN ({_in(LEVELS)})"
    )
    op.create_index(
        "ix_tracked_companies_evidence_level", "tracked_companies", ["evidence_level"]
    )


def downgrade() -> None:
    op.drop_index("ix_tracked_companies_evidence_level", table_name="tracked_companies")
    op.drop_constraint("competitor_evidence", "tracked_companies", type_="check")
    op.drop_constraint("competitor_type", "tracked_companies", type_="check")
    op.drop_constraint(
        op.f("fk_tracked_companies_evidence_article_id_articles"),
        "tracked_companies", type_="foreignkey",
    )
    for column in (
        "location", "confidence", "evidence_snippet", "evidence_url",
        "evidence_article_id", "evidence_level", "competitor_type",
    ):
        op.drop_column("tracked_companies", column)

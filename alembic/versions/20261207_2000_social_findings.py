"""Add social_findings, and widen the development vocabulary to fit them.

Step 7 of §5: what the model read out of what a competitor published about
itself.

**A table of its own rather than a nullable `article_id`.** A post is not an
article, and `company_developments.article_id` being NOT NULL is load-bearing
in three places -- that table's docstring, its API contract, and the unique
constraint that makes re-analysis safe. Making it nullable so a second kind
of source could share the row would have traded a guarantee for a join.
`social_findings.social_post_id` is NOT NULL in exactly the same way and for
exactly the same reason: a claim about a competitor that cannot name what it
was read from cannot be stored.

`tracked_company_id` is denormalised off the post's profile. Every read of
this table asks "what has this competitor been saying", and making the common
question travel two joins to reach the company would be the wrong shape.

**`development_kind` gains CAMPAIGN and POSITIONING.** One vocabulary serves
both tables: a competitor opening a branch is the same kind of fact whether a
newspaper reported it or the company announced it. The two new values are the
ones a company says about itself that a newspaper rarely prints -- a
promotion, and a stated change in who it is for. Widening the check means
dropping and recreating it, which is the cost `vocab()` documents and accepts.

Revision ID: f4c0a9e31b7d
Revises: d8a37f61e204
Create Date: 2026-12-07 20:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f4c0a9e31b7d"
down_revision: str | None = "d8a37f61e204"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The stored form is the enum's NAME, not its value -- that is SQLAlchemy's
# default for a PEP-435 enum and what every earlier migration here wrote.
KINDS_BEFORE = (
    "PROJECT", "EXPANSION", "PRODUCT", "PRICING", "HIRING",
    "PARTNERSHIP", "FINANCIAL", "REGULATORY", "OTHER",
)
KINDS_AFTER = (
    "PROJECT", "EXPANSION", "PRODUCT", "PRICING", "HIRING",
    "PARTNERSHIP", "FINANCIAL", "REGULATORY", "CAMPAIGN", "POSITIONING",
    "OTHER",
)
VERIFICATIONS = ("REPORTED", "ASSESSED")


def _in(values: Sequence[str]) -> str:
    return ", ".join(f"'{value}'" for value in values)


def upgrade() -> None:
    # -- widen the shared vocabulary ----------------------------------------
    # The bare name, not the rendered one. `drop_constraint` runs the
    # metadata naming convention over what it is given, so passing the full
    # "ck_company_developments_development_kind" produces
    # "ck_company_developments_ck_company_developments_develop_0c41" and
    # fails against a real database. Caught by rendering the migration
    # offline before trusting it.
    op.drop_constraint("development_kind", "company_developments", type_="check")
    op.create_check_constraint(
        "development_kind", "company_developments", f"kind IN ({_in(KINDS_AFTER)})"
    )

    # -- the findings themselves --------------------------------------------
    op.create_table(
        "social_findings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("tracked_company_id", sa.Integer(), nullable=False),
        sa.Column("social_post_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("verification", sa.String(length=40), nullable=False),
        sa.Column("headline", sa.String(length=300), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=True),
        sa.Column("location", sa.String(length=120), nullable=True),
        sa.Column("occurred_on", sa.Date(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["tracked_company_id"],
            ["tracked_companies.id"],
            name=op.f("fk_social_findings_tracked_company_id_tracked_companies"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["social_post_id"],
            ["social_posts.id"],
            name=op.f("fk_social_findings_social_post_id_social_posts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_social_findings")),
        # Analysis re-runs. A second pass over the same upload must not
        # double the list.
        sa.UniqueConstraint(
            "social_post_id", "kind", name="uq_social_finding_scope"
        ),
        sa.CheckConstraint(
            f"kind IN ({_in(KINDS_AFTER)})",
            name=op.f("ck_social_findings_development_kind"),
        ),
        sa.CheckConstraint(
            f"verification IN ({_in(VERIFICATIONS)})",
            name=op.f("ck_social_findings_development_verification"),
        ),
    )
    op.create_index(
        op.f("ix_social_findings_tracked_company_id"),
        "social_findings",
        ["tracked_company_id"],
    )
    op.create_index(
        op.f("ix_social_findings_social_post_id"), "social_findings", ["social_post_id"]
    )
    op.create_index(op.f("ix_social_findings_kind"), "social_findings", ["kind"])
    op.create_index(
        "ix_social_findings_company_kind",
        "social_findings",
        ["tracked_company_id", "kind"],
    )
    # TimestampMixin indexes created_at on every table that uses it.
    op.create_index(
        op.f("ix_social_findings_created_at"), "social_findings", ["created_at"]
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_social_findings_created_at"), table_name="social_findings")
    op.drop_index("ix_social_findings_company_kind", table_name="social_findings")
    op.drop_index(op.f("ix_social_findings_kind"), table_name="social_findings")
    op.drop_index(
        op.f("ix_social_findings_social_post_id"), table_name="social_findings"
    )
    op.drop_index(
        op.f("ix_social_findings_tracked_company_id"), table_name="social_findings"
    )
    op.drop_table("social_findings")

    # Narrowing the vocabulary again would orphan any development stored
    # under one of the two new kinds. Nothing writes them to this table today
    # -- the news extractor's prompt does not offer them -- but a hand-written
    # row could, so they are cleared rather than left to fail the constraint.
    op.execute(
        "UPDATE company_developments SET kind = 'OTHER' "
        "WHERE kind IN ('CAMPAIGN', 'POSITIONING')"
    )
    op.drop_constraint("development_kind", "company_developments", type_="check")
    op.create_check_constraint(
        "development_kind", "company_developments", f"kind IN ({_in(KINDS_BEFORE)})"
    )

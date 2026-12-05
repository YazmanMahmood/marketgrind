"""Add the article body-extraction state, and widen the pipeline stage list.

An RSS feed gives a headline and a link, never the article. Until now the
pipeline stored exactly what the feed gave it, so `article_content` was empty
for every RSS source -- which is all of them -- and the model was reading
headlines. Topics and summaries still came back correct, and not one figure
was ever extracted, because figures live in the body.

`articles.body_status` is the record of fetching that body: pending, done,
empty, failed, disallowed or skipped. It sits on `articles` rather than on
`article_content` because the article row carries pipeline state and the
content row carries text, and a failed fetch has state but no text to hang it
on. `body_attempts` bounds the retries and `body_error` says, in words, why a
row is not DONE.

**Existing rows are backfilled to `done` where we already have text and
`pending` where we do not.** That is the honest reading: a row with a body got
it from the HTML path, which really did fetch the page, and a row without one
has genuinely never been fetched.

The `pipeline_stage` CHECK constraint also has to be widened for the new
EXTRACTED stage. That is the cost of a vocabulary with a constraint on it, and
the constraint is why this is a visible migration rather than a silent string.

Revision ID: a81c3f6d59e4
Revises: f3a9d61c47be
Create Date: 2026-12-05 20:15:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a81c3f6d59e4"
down_revision: str | None = "f3a9d61c47be"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Stored as the enum's *name*, in capitals: that is what SQLAlchemy writes
#: into a `vocab()` column and what the CHECK constraint allows.
BODY_STATUSES = ("PENDING", "DONE", "EMPTY", "FAILED", "DISALLOWED", "SKIPPED")

#: The pipeline stages, with EXTRACTED added between DEDUPED and ANALYSED.
PIPELINE_STAGES_NEW = (
    "COLLECTED", "DEDUPED", "PREFILTERED_OUT", "EXTRACTED",
    "ANALYSED", "ANALYSIS_FAILED", "RELEVANT", "MATCHED", "ALERTED",
)
PIPELINE_STAGES_OLD = tuple(s for s in PIPELINE_STAGES_NEW if s != "EXTRACTED")


def _in_list(values: Sequence[str]) -> str:
    return ", ".join(f"'{value}'" for value in values)


def upgrade() -> None:
    op.add_column(
        "articles",
        sa.Column(
            "body_status",
            sa.String(length=40),
            nullable=False,
            server_default="PENDING",
        ),
    )
    op.add_column(
        "articles",
        sa.Column("body_attempts", sa.SmallInteger(), nullable=False, server_default="0"),
    )
    op.add_column("articles", sa.Column("body_error", sa.String(length=200), nullable=True))

    # An article we already have text for was fetched by the HTML path and is
    # genuinely done; everything else has never been fetched.
    op.execute(
        """
        UPDATE articles SET body_status = 'DONE'
        WHERE id IN (
            SELECT article_id FROM article_content
            WHERE body IS NOT NULL AND char_count > 0
        )
        """
    )

    op.create_check_constraint(
        "article_body_status",
        "articles",
        f"body_status IN ({_in_list(BODY_STATUSES)})",
    )
    op.create_index(
        "ix_articles_body_status", "articles", ["body_status"], unique=False
    )
    op.create_index(
        "ix_articles_body_queue", "articles", ["body_status", "fetched_at"], unique=False
    )

    # Widen the pipeline stage vocabulary for EXTRACTED.
    op.drop_constraint("pipeline_stage", "pipeline_event", type_="check")
    op.create_check_constraint(
        "pipeline_stage",
        "pipeline_event",
        f"stage IN ({_in_list(PIPELINE_STAGES_NEW)})",
    )


def downgrade() -> None:
    op.drop_constraint("pipeline_stage", "pipeline_event", type_="check")
    op.execute("DELETE FROM pipeline_event WHERE stage = 'EXTRACTED'")
    op.create_check_constraint(
        "pipeline_stage",
        "pipeline_event",
        f"stage IN ({_in_list(PIPELINE_STAGES_OLD)})",
    )

    op.drop_index("ix_articles_body_queue", table_name="articles")
    op.drop_index("ix_articles_body_status", table_name="articles")
    op.drop_constraint("article_body_status", "articles", type_="check")
    op.drop_column("articles", "body_error")
    op.drop_column("articles", "body_attempts")
    op.drop_column("articles", "body_status")

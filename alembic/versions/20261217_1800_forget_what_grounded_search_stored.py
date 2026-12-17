"""Forget what grounded search stored.

Until 17 December 2026 a nightly job asked Gemini's Google Search tool for
each watched company's public posts and wrote the answers to
`company_social_profiles` and `social_posts`, where the analysis step read
them into `social_findings`. The Gemini API terms forbid storing, caching
or analysing grounded results, so the job is gone and this revision removes
what it wrote.

The rows are found by the one sentence that only that code ever wrote into
`evidence_note`. YouTube accounts and anything the company's own website
declared carry different notes and are untouched. Findings go first, then
posts, then the accounts, in the order the foreign keys require.

Revision ID: e3f4a5b6c7d8
Revises: d2e3f4a5b6c7
Create Date: 2026-12-17 18:00:00
"""

from __future__ import annotations

from alembic import op

revision: str = "e3f4a5b6c7d8"
down_revision: str | None = "d2e3f4a5b6c7"
branch_labels = None
depends_on = None

#: The start of the note `app/social/search.py` wrote, verbatim. Nothing
#: else in the codebase has ever written a note beginning this way.
SEARCH_NOTE = "Found by searching Google for the company%"


def upgrade() -> None:
    op.execute(
        """
        DELETE FROM social_findings
        WHERE social_post_id IN (
            SELECT p.id FROM social_posts p
            JOIN company_social_profiles a ON a.id = p.profile_id
            WHERE a.evidence_note LIKE '%s'
        )
        """
        % SEARCH_NOTE
    )
    op.execute(
        """
        DELETE FROM social_posts
        WHERE profile_id IN (
            SELECT id FROM company_social_profiles
            WHERE evidence_note LIKE '%s'
        )
        """
        % SEARCH_NOTE
    )
    op.execute(
        "DELETE FROM company_social_profiles WHERE evidence_note LIKE '%s'" % SEARCH_NOTE
    )


def downgrade() -> None:
    # The rows were removed because the terms do not allow keeping them.
    # There is nothing to restore them from, and nothing should.
    pass

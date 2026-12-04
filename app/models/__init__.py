"""Database models.

Phase 1 adds the real tables here (articles, sources, users, and the
monitoring tables the admin portal reads: source_fetch_log, llm_call_log,
pipeline_event, translation_log, incident).

Every model must be imported in this file, because Alembic's autogenerate only
sees tables that have been imported by the time it inspects Base.metadata.
"""

from app.db import Base

__all__ = ["Base"]

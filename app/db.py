"""Database connection and session handling.

MarketGrind uses SQLAlchemy 2 in its plain synchronous form, on purpose.

Why synchronous: the whole product is one small app, one worker and one
Postgres on a modest machine. Async SQLAlchemy would add a second mental model
(async sessions, async migrations, greenlet errors that are hard to read) for a
workload that is nowhere near needing it. FastAPI runs a plain `def` endpoint
in a thread pool, so sync handlers stay out of the event loop's way. One model,
easy to maintain.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import MetaData, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings

settings = get_settings()

engine = create_engine(
    settings.database_url,
    pool_size=settings.db_pool_size,
    max_overflow=settings.db_max_overflow,
    # Check a pooled connection is still alive before handing it out. Without
    # this, a connection dropped overnight surfaces as a confusing error on the
    # first scheduled job of the morning.
    pool_pre_ping=True,
    pool_recycle=1800,
    future=True,
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


# Giving constraints predictable names means Alembic can generate migrations
# that alter or drop them later. Without a naming convention, Postgres invents
# names and autogenerate produces migrations that fail on the way down.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Parent of every table in the system. Phase 1 fills this out."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


@contextmanager
def session_scope() -> Iterator[Session]:
    """A transaction that commits on success and rolls back on error.

    For background jobs and scripts:

        with session_scope() as db:
            db.add(thing)
    """
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def get_db() -> Iterator[Session]:
    """FastAPI dependency. Read-only by default; endpoints commit explicitly."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_connection() -> tuple[bool, str | None]:
    """Is the database reachable? Returns (ok, error message).

    Used by /health and, from Phase 4, by the admin health page. It returns a
    result instead of raising so a health check can report "down" rather than
    itself crashing.
    """
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True, None
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"

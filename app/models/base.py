"""Shared building blocks for every table.

Two conventions hold everywhere in this schema:

**Times are stored in UTC and displayed in Pakistan time.** Every timestamp
column is timezone-aware. Storing local time is how you end up with an hour of
duplicated or missing articles twice a year; converting at the edge, where it
is shown to a person, is the only arrangement that stays correct.

**Short fixed vocabularies are text with a CHECK constraint, not PostgreSQL
ENUM types.** Adding a value to a native PG enum inside a migration is awkward
and nearly impossible to reverse. A VARCHAR with a check is just as safe, reads
plainly in psql, and changes with one ALTER.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import DateTime, Enum, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

__all__ = ["Base", "TimestampMixin", "utcnow", "vocab"]


def utcnow() -> dt.datetime:
    """Timezone-aware 'now'. Use this, never datetime.utcnow()."""
    return dt.datetime.now(dt.UTC)


def vocab(enum_cls: type, name: str) -> Enum:
    """A column holding one value from a small fixed set.

    Rendered as VARCHAR plus a CHECK constraint rather than a native PostgreSQL
    enum, for the reason given at the top of this file.

    `create_constraint=True` is not SQLAlchemy's default and is deliberate.
    Without it the column is a plain VARCHAR that will accept any string, and
    the only validation is in Python -- which does nothing for a seed script, a
    hand-written UPDATE or a migration that backfills a column. The cost is
    that adding a value to one of these vocabularies needs a migration to widen
    the constraint. For lists the product treats as fixed, that is the right
    trade: it should be a visible, deliberate change.
    """
    return Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        validate_strings=True,
        length=40,
    )


class TimestampMixin:
    """created_at / updated_at, filled in by the database itself.

    Using a server default means a row written by a migration, a seed script or
    a hand-typed INSERT gets a correct timestamp too -- not only rows that went
    through the ORM.
    """

    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

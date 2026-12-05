"""Sessions, stored in the database.

Phase 4 signed the whole session into a cookie, which was right for an admin
portal with two accounts: nothing to store, nothing to clean up. It has one
property that does not survive contact with real users, though — a signed
cookie cannot be revoked. "Sign out everywhere" cannot work, and deactivating
an account leaves the person signed in until their cookie happens to expire.

So the cookie now carries a *session id* rather than the session itself, and
the `sessions` row is the authority. The cookie is still signed, so a forged
id never reaches a database lookup; the row is still checked, so a stolen
cookie stops working the moment the session is deleted. The schema has had
this table since Phase 1; this is what it was for.

The id is 32 bytes of randomness. It is not a password and is never shown to
anybody, so it does not need hashing at rest in the way a password does — but
it does need to be long enough that guessing one is not worth attempting.
"""

from __future__ import annotations

import datetime as dt
import secrets

from sqlalchemy import delete, select
from sqlalchemy.orm import Session as DbSession

from app.logging import get_logger
from app.models.user import Session, User

log = get_logger("sessions")

#: How long a session lasts without being used again. Twelve hours for an
#: admin was right when the cookie could not be revoked; now that it can, a
#: fortnight is reasonable for a product somebody checks each morning, and
#: signing out actually signs them out.
SESSION_LIFETIME = dt.timedelta(days=14)

#: `last_seen_at` is written at most this often. Updating it on every request
#: turns every page view into a write, which is a lot of database traffic to
#: record something nobody needs to the second.
LAST_SEEN_RESOLUTION = dt.timedelta(minutes=5)


def new_session_id() -> str:
    return secrets.token_urlsafe(32)


def create(
    db: DbSession,
    user: User,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> Session:
    """Start a session for this user."""
    now = dt.datetime.now(dt.UTC)
    session = Session(
        id=new_session_id(),
        user_id=user.id,
        created_at=now,
        expires_at=now + SESSION_LIFETIME,
        last_seen_at=now,
        ip_address=ip_address,
        # The full header can be enormous and is only ever read by a person
        # wondering "was that me?", so the column is bounded.
        user_agent=(user_agent or "")[:300] or None,
    )
    db.add(session)
    user.last_login_at = now
    db.commit()
    return session


def resolve(db: DbSession, session_id: str | None) -> User | None:
    """The user this session belongs to, or None.

    Returns None for an expired session, a deleted one, a deactivated user and
    an id that never existed. The caller treats all four the same way, and
    distinguishing them would only tell an attacker which part they got right.
    """
    if not session_id:
        return None

    session = db.get(Session, session_id)
    if session is None:
        return None

    now = dt.datetime.now(dt.UTC)
    expires = session.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=dt.UTC)
    if expires <= now:
        # Tidy up on the way past. A session nobody can use should not sit in
        # the table waiting for a cleanup job that might not be running.
        db.delete(session)
        db.commit()
        return None

    user = db.get(User, session.user_id)
    if user is None or not user.is_active:
        return None

    last_seen = session.last_seen_at
    if last_seen is not None and last_seen.tzinfo is None:
        last_seen = last_seen.replace(tzinfo=dt.UTC)
    if last_seen is None or now - last_seen > LAST_SEEN_RESOLUTION:
        session.last_seen_at = now
        # Sliding expiry: somebody using the product every day is not signed
        # out a fortnight after they first signed in.
        session.expires_at = now + SESSION_LIFETIME
        db.commit()

    return user


def destroy(db: DbSession, session_id: str | None) -> None:
    """Sign out. Idempotent: signing out twice is not an error."""
    if not session_id:
        return
    session = db.get(Session, session_id)
    if session is not None:
        db.delete(session)
        db.commit()


def destroy_all_for(db: DbSession, user_id: int, except_id: str | None = None) -> int:
    """Sign a user out everywhere.

    What a password change calls, and what "sign out my other devices" calls.
    This is the thing a signed cookie could not do.
    """
    statement = delete(Session).where(Session.user_id == user_id)
    if except_id:
        statement = statement.where(Session.id != except_id)
    result = db.execute(statement)
    db.commit()
    return result.rowcount or 0


def active_for(db: DbSession, user_id: int) -> list[Session]:
    """This user's live sessions, newest first, for the settings page."""
    now = dt.datetime.now(dt.UTC)
    return list(
        db.scalars(
            select(Session)
            .where(Session.user_id == user_id, Session.expires_at > now)
            .order_by(Session.created_at.desc())
        )
    )


def purge_expired(db: DbSession) -> int:
    """Delete sessions that have run out. Called by a worker job."""
    result = db.execute(
        delete(Session).where(Session.expires_at <= dt.datetime.now(dt.UTC))
    )
    db.commit()
    count = result.rowcount or 0
    if count:
        log.info("expired sessions purged", extra={"count": count})
    return count

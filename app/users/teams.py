"""Teams: colleagues who read one business's MarketGrind together.

The business is the owner's account -- its profile, matches, estimates and
watched companies. A member is a separate account, with their own password,
sessions, email address and alert settings, linked to the owner's by
`users.business_owner_id`. Every route that reads or changes the business
resolves a member to the owner (`app/api/v1/deps.py`); the routes about the
person -- password, sessions, email settings, deleting the account -- stay
the member's own. A member's own earlier profile, if they had one, is left
untouched and comes back if they leave.

Roles are two: the owner, who invites and removes; a member, who reads,
edits the business profile and can leave. Every change to the business
profile is written to an audit log with who made it.

Invitations are links, not emails sent from here: the owner copies the link
and sends it however they like. It works for seven days, once, and only for
the address it names.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User
from app.models.workspace import ProfileAudit, TeamInvite

INVITE_DAYS = 7
MAX_MEMBERS = 20


def business_of(user: User) -> User:
    """The account whose business this person reads: their owner's, or their own."""
    owner = getattr(user, "business_owner", None)
    if getattr(user, "business_owner_id", None) and owner is not None and owner.is_active:
        return owner
    return user


def is_owner(user: User) -> bool:
    return not getattr(user, "business_owner_id", None)


def members_of(db: Session, owner: User) -> list[User]:
    return list(db.scalars(select(User).where(User.business_owner_id == owner.id).order_by(User.email)))


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def invite(db: Session, owner: User, email: str, now: dt.datetime | None = None) -> tuple[TeamInvite, str]:
    """Create an invitation. Returns it and the one-time token for the link."""
    if not is_owner(owner):
        raise PermissionError("Only the owner can invite.")
    address = email.strip().lower()
    if "@" not in address or len(address) > 320:
        raise ValueError("That does not look like an email address.")
    if address == owner.email.lower():
        raise ValueError("That is your own address.")
    if len(members_of(db, owner)) >= MAX_MEMBERS:
        raise ValueError(f"A team can have up to {MAX_MEMBERS} members.")
    now = now or dt.datetime.now(dt.UTC)
    token = secrets.token_urlsafe(24)
    row = TeamInvite(
        owner_id=owner.id, email=address, token_hash=_hash(token),
        created_at=now, expires_at=now + dt.timedelta(days=INVITE_DAYS),
    )
    db.add(row)
    db.commit()
    return row, token


def pending(db: Session, owner: User, now: dt.datetime | None = None) -> list[TeamInvite]:
    now = now or dt.datetime.now(dt.UTC)
    return list(db.scalars(
        select(TeamInvite).where(
            TeamInvite.owner_id == owner.id,
            TeamInvite.accepted_at.is_(None),
            TeamInvite.expires_at > now,
        ).order_by(TeamInvite.created_at.desc())
    ))


def accept(db: Session, person: User, token: str, now: dt.datetime | None = None) -> User:
    """Join the team the token invites to. Returns the owner."""
    now = now or dt.datetime.now(dt.UTC)
    row = db.scalar(select(TeamInvite).where(TeamInvite.token_hash == _hash(token)))
    if row is None or row.accepted_at is not None or row.expires_at <= now:
        raise ValueError("This invitation has expired or has already been used.")
    if row.email != person.email.lower():
        raise ValueError("This invitation is for a different email address.")
    if row.owner_id == person.id:
        raise ValueError("This is your own team.")
    if members_of(db, person):
        raise ValueError("You have your own team; remove its members before joining another.")
    owner = db.get(User, row.owner_id)
    if owner is None or not owner.is_active:
        raise ValueError("That team no longer exists.")
    person.business_owner_id = owner.id
    person.team_role = "member"
    row.accepted_at = now
    row.accepted_by = person.id
    record(db, owner, person, "joined", {"email": person.email}, commit=False)
    db.commit()
    return owner


def remove(db: Session, owner: User, member_id: int) -> User:
    if not is_owner(owner):
        raise PermissionError("Only the owner can remove a member.")
    member = db.get(User, member_id)
    if member is None or member.business_owner_id != owner.id:
        raise LookupError("Not a member of your team.")
    member.business_owner_id = None
    member.team_role = None
    record(db, owner, owner, "removed member", {"email": member.email}, commit=False)
    db.commit()
    return member


def leave(db: Session, person: User) -> None:
    owner = getattr(person, "business_owner", None)
    if owner is None:
        raise LookupError("You are not on anybody's team.")
    person.business_owner_id = None
    person.team_role = None
    record(db, owner, person, "left", {"email": person.email}, commit=False)
    db.commit()


def record(db: Session, owner: User, actor: User, action: str, detail: dict | None = None,
           commit: bool = True) -> ProfileAudit:
    """Write one line of the business's audit log: who changed what."""
    row = ProfileAudit(
        owner_id=owner.id, actor_id=actor.id, actor_email=actor.email,
        action=action[:60], detail=detail or {}, created_at=dt.datetime.now(dt.UTC),
    )
    db.add(row)
    if commit:
        db.commit()
    return row


def audit_log(db: Session, owner: User, limit: int = 100) -> list[ProfileAudit]:
    return list(db.scalars(
        select(ProfileAudit).where(ProfileAudit.owner_id == owner.id)
        .order_by(ProfileAudit.created_at.desc()).limit(limit)
    ))

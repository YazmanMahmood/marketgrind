"""Notes, tags and sharing on feed items and watched companies.

Notes and tags belong to the business, so everyone on its team sees and
edits the same ones: an item's on its match row, a company's on its
tracked_companies row. Sharing is person to person inside one team: the
sender picks a teammate and adds a comment; the teammate sees it under
"Shared with you" on Today, and is sent the same words as an alert on
their own alert settings.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

MAX_NOTE = 2000
MAX_TAGS = 10
MAX_TAG = 30
MAX_COMMENT = 500


def clean_tags(tags) -> list[str]:
    out: list[str] = []
    for raw in tags or []:
        tag = " ".join(str(raw).strip().lower().split())[:MAX_TAG]
        if tag and tag not in out:
            out.append(tag)
    return out[:MAX_TAGS]


def save_item(db: Session, match, note: str | None, tags) -> None:
    match.note = (note or "").strip()[:MAX_NOTE] or None
    match.tags = clean_tags(tags)
    db.commit()


def save_company(db: Session, company, note: str | None, tags) -> None:
    company.reader_note = (note or "").strip()[:MAX_NOTE] or None
    company.tags = clean_tags(tags)
    db.commit()


def teammates(db: Session, business, person) -> list:
    """Everyone who reads this business, except the person asking."""
    from app.models.user import User

    people = db.scalars(
        select(User).where(
            or_(User.id == business.id, User.business_owner_id == business.id), User.is_active.is_(True)
        )
    ).all()
    return [row for row in people if row.id != person.id]


def share(db: Session, business, person, to_id: int, comment: str, article_id: int | None = None,
          company_id: int | None = None, send=None):
    """Share an item or a company with a teammate, with a comment."""
    from app.models.workspace import Share

    if (article_id is None) == (company_id is None):
        raise ValueError("Share one item or one company.")
    recipient = next((row for row in teammates(db, business, person) if row.id == to_id), None)
    if recipient is None:
        raise LookupError("That person is not on your team.")
    row = Share(
        owner_id=business.id, from_id=person.id, from_email=person.email, to_id=recipient.id,
        article_id=article_id, company_id=company_id, comment=(comment or "").strip()[:MAX_COMMENT] or None,
    )
    db.add(row)
    db.commit()
    if send is not None:
        title = _title(db, row)
        lines = [f"{person.full_name or person.email} shared this with you: {title}."]
        if row.comment:
            lines.append(f"“{row.comment}”")
        send(db, recipient, f"Shared with you: {title}"[:180], lines, _link(row))
    return row


def _title(db: Session, row) -> str:
    from app.models.content import Article
    from app.models.user import TrackedCompany

    if row.article_id is not None:
        article = db.get(Article, row.article_id)
        return article.display_title if article else "an item"
    company = db.get(TrackedCompany, row.company_id)
    return company.name if company else "a company"


def _link(row) -> str:
    return f"/feed/{row.article_id}" if row.article_id is not None else f"/competitors/{row.company_id}"


def received(db: Session, person, limit: int = 20) -> list[tuple[object, str, str]]:
    """What teammates shared with this person, unread first, with title and link."""
    from app.models.workspace import Share

    rows = db.scalars(
        select(Share)
        .where(Share.to_id == person.id)
        .order_by(Share.read_at.is_not(None), Share.created_at.desc())
        .limit(limit)
    ).all()
    return [(row, _title(db, row), _link(row)) for row in rows]


def mark_read(db: Session, person, share_id: int) -> bool:
    from app.models.workspace import Share

    row = db.get(Share, share_id)
    if row is None or row.to_id != person.id:
        return False
    row.read_at = row.read_at or dt.datetime.now(dt.UTC)
    db.commit()
    return True

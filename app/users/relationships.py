"""What a watched company is to this business, in the words of an alert.

A company match used to say "you track Lucky Cement" whatever Lucky Cement
was to the reader. A supplier's news and a rival's news ask different things
of a business -- a supplier winning a big contract may mean a delivery
slipping; a rival winning it is a lost bid -- so the reason now says which:
"Lucky Cement, your supplier". The relationship is the one the reader chose
when they watched the company (TrackedCompany.relationship_type); nothing is
inferred.

Looked up once per database session and reader, so a feed page of fifty
items costs one query, not fifty.
"""

from __future__ import annotations

from sqlalchemy import inspect as sa_inspect
from sqlalchemy import select

PHRASES = {
    "supplier": "it names {value}, your supplier",
    "customer": "it names {value}, your customer",
    "competitor": "it names {value}, a competitor you watch",
}
DEFAULT = "you track {value}"


def relationships_for(db, user_id: int) -> dict[str, str]:
    """normalised company name -> relationship, for one reader, cached on the session."""
    from app.models.user import TrackedCompany
    from app.sources.normalize import normalize_company

    cache = db.info.setdefault("company_relationships", {})
    if user_id not in cache:
        rows = db.execute(
            select(TrackedCompany.name, TrackedCompany.relationship_type).where(TrackedCompany.user_id == user_id)
        ).all()
        cache[user_id] = {
            normalize_company(name): getattr(kind, "value", kind) for name, kind in rows if name and kind
        }
    return cache[user_id]


def relationship_of(match) -> str | None:
    """The relationship behind a company match, when it can be known."""
    from app.sources.normalize import normalize_company

    try:
        session = sa_inspect(match).session
    except Exception:  # noqa: BLE001 -- a plain object in a test, or a detached row
        session = None
    if session is None or not getattr(match, "matched_value", None):
        return None
    return relationships_for(session, match.user_id).get(normalize_company(match.matched_value))


def company_reason(match) -> str:
    value = match.matched_value or ""
    return PHRASES.get(relationship_of(match) or "", DEFAULT).format(value=value)

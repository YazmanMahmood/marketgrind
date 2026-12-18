"""Open tenders matched to a business, with reminders before they close.

From official procurement registers whose terms allow our use, with the
closing date the buyer published. Matching is plain word matching against
the reader's own terms; nothing here is read or ranked by a model.

Sources, as verified on 19 December 2026:

  GB  Find a Tender (find-tender.service.gov.uk), the UK government's
      register for higher-value contracts. OCDS release packages from its
      public API; each package states its licence as the Open Government
      Licence v3. Closing date: `tender.tenderPeriod.endDate`.

Not yet: Pakistan's PPRA and the other markets' registers have no verified
feed whose terms we have read (docs/research-2026-12-18.md); the page says
so for each market rather than showing nothing silently.

What a reader gets:
  - an alert when new open tenders match their terms (once per tender);
  - for a tender they asked to be reminded about, an alert seven days and
    two days before it closes, counted in the business's own time zone.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.logging import get_logger

log = get_logger("tenders")

API = "https://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages"
SOURCE_NAME = "Find a Tender"
SOURCE_SLUG = "find-tender-service-gov-uk"
NOTICE_URL = "https://www.find-tender.service.gov.uk/Notice/{id}"
PAGE_SIZE = 100
REMIND_AT = (7, 2)
MAX_IN_ALERT = 5

COVERAGE = {
    "GB": {"source": SOURCE_NAME, "note": None},
    "PK": {"source": None, "note": "No official tender register for Pakistan has been verified for use yet."},
}


@dataclass
class Parsed:
    ref: str
    title: str
    description: str
    buyer: str
    category: str
    url: str
    published_at: dt.datetime | None
    closes_at: dt.datetime | None
    value_amount: float | None
    value_currency: str | None


def _when(value) -> dt.datetime | None:
    if not value:
        return None
    try:
        parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt.UTC)


def parse_package(content: bytes | str) -> list[Parsed]:
    """Open tenders in one OCDS release package. Anything without a stated
    closing date or not active is skipped: a reminder needs a real date."""
    data = json.loads(content)
    out: list[Parsed] = []
    for release in data.get("releases") or []:
        tender = release.get("tender") or {}
        closes = _when((tender.get("tenderPeriod") or {}).get("endDate"))
        if closes is None or tender.get("status") not in (None, "active"):
            continue
        value = tender.get("value") or {}
        out.append(
            Parsed(
                ref=str(release.get("ocid") or release.get("id")),
                title=(tender.get("title") or "").strip()[:500],
                description=(tender.get("description") or "").strip()[:2000],
                buyer=((release.get("buyer") or {}).get("name") or "").strip()[:200],
                category=((tender.get("classification") or {}).get("description") or "").strip()[:200],
                url=NOTICE_URL.format(id=release.get("id")),
                published_at=_when(release.get("date")),
                closes_at=closes,
                value_amount=float(value["amount"]) if isinstance(value.get("amount"), (int, float)) else None,
                value_currency=value.get("currency"),
            )
        )
    return out


def collect(db: Session, client=None) -> int:
    """Read the newest page of open tenders. New ones stored, known ones updated.

    Stored in the `tenders` table against the Find a Tender source row
    (config/sources.yaml; run `sync-sources` first). Keyed by the notice URL.
    """
    from app.models.content import Tender
    from app.models.source import Source
    from app.sources.http import PoliteClient

    source = db.scalar(select(Source).where(Source.slug == SOURCE_SLUG))
    if source is None:
        log.warning("tender source missing; run sync-sources", extra={"slug": SOURCE_SLUG})
        return 0
    own = client is None
    client = client or PoliteClient()
    try:
        page = client.get(f"{API}?stages=tender&limit={PAGE_SIZE}", delay=2)
        if not page.ok or not page.content:
            log.warning("tender register unavailable", extra={"status": page.status, "error": page.error})
            return 0
        parsed = parse_package(page.content)
    finally:
        if own:
            client.close()
    hashes = {hashlib.sha256(item.url.encode()).hexdigest(): item for item in parsed}
    held = {row.url_hash: row for row in db.scalars(select(Tender).where(Tender.url_hash.in_(list(hashes))))}
    now = dt.datetime.now(dt.UTC)
    stored = 0
    for digest, item in hashes.items():
        row = held.get(digest)
        if row is None:
            row = Tender(source_id=source.id, url=item.url, url_hash=digest, title=item.title or "(untitled)", fetched_at=now)
            db.add(row)
            stored += 1
        row.title = item.title or row.title
        row.organisation = item.buyer or None
        row.reference_no = item.ref[:120]
        row.sector = item.category[:120] or None
        row.published_at = item.published_at
        row.closing_at = item.closes_at
        row.estimated_value = item.value_amount
        row.currency = (item.value_currency or "GBP")[:3]
        row.extra = {"description": item.description, "register": SOURCE_NAME}
        row.fetched_at = now
    db.commit()
    return stored


def terms_for(user) -> list[str]:
    """The words a business is matched on: the terms it asked us to watch,
    what it buys, and its own sector's names. Short words are left out."""
    from app.business.industries import dependencies_for

    deps = dependencies_for(user.profile)
    words = {*deps.keywords, *deps.commodities, *deps.labels, deps.industry.label.lower()}
    return sorted({w.strip().lower() for w in words if w and len(w.strip()) >= 4})


def matched_term(tender, terms: list[str]) -> str | None:
    description = (tender.extra or {}).get("description") if isinstance(tender.extra, dict) else None
    text = " ".join(filter(None, [tender.title, description, tender.sector])).lower()
    for term in terms:
        if re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text):
            return term
    return None


def open_for(db: Session, markets, now: dt.datetime | None = None) -> list:
    """Tenders still open in these markets, soonest closing first."""
    from app.models.content import Tender
    from app.models.source import Source

    now = now or dt.datetime.now(dt.UTC)
    return list(
        db.scalars(
            select(Tender)
            .join(Source, Source.id == Tender.source_id)
            .where(Source.country.in_(list(markets)), Tender.closing_at > now)
            .order_by(Tender.closing_at)
        )
    )


def matches_for(db: Session, user, now: dt.datetime | None = None) -> list[tuple[object, str]]:
    terms = terms_for(user)
    markets = user.profile.market_codes if user.profile else ("PK",)
    found = []
    for tender in open_for(db, markets, now):
        term = matched_term(tender, terms)
        if term:
            found.append((tender, term))
    return found


def days_left(user, closes_at: dt.datetime, now: dt.datetime | None = None) -> int:
    """Whole days until closing, on the business's own calendar."""
    from app.timezones import zone_for

    zone = zone_for(user)
    today = (now or dt.datetime.now(dt.UTC)).astimezone(zone).date()
    return (closes_at.astimezone(zone).date() - today).days


def _send(db, user, subject, lines, link):
    from app.alerts.outbound import send_alert

    return send_alert(db, user, subject, lines, link=link)


def alert_new(db: Session, user, send=_send, now: dt.datetime | None = None) -> int:
    """One alert for tenders that newly match this business."""
    from app.models.workspace import TenderMatch

    known = set(db.scalars(select(TenderMatch.tender_id).where(TenderMatch.user_id == user.id)))
    fresh = [(t, term) for t, term in matches_for(db, user, now) if t.id not in known]
    if not fresh:
        return 0
    for tender, term in fresh:
        db.add(TenderMatch(user_id=user.id, tender_id=tender.id, matched_term=term))
    db.commit()
    lines = [
        f"{t.title} ({t.organisation or 'buyer not named'}). Closes {t.closing_at:%d %b %Y}. Matched on “{term}”."
        for t, term in fresh[:MAX_IN_ALERT]
    ]
    if len(fresh) > MAX_IN_ALERT:
        lines.append(f"And {len(fresh) - MAX_IN_ALERT} more on the Opportunities page.")
    send(db, user, f"{len(fresh)} new tender{'s' if len(fresh) != 1 else ''} for your business", lines, "/market/opportunities")
    return len(fresh)


def remind(db: Session, user, send=_send, now: dt.datetime | None = None) -> int:
    """Reminders seven and two days before a watched tender closes. Each once."""
    from app.models.content import Tender
    from app.models.workspace import TenderMatch

    now = now or dt.datetime.now(dt.UTC)
    rows = db.execute(
        select(TenderMatch, Tender)
        .join(Tender, Tender.id == TenderMatch.tender_id)
        .where(TenderMatch.user_id == user.id, TenderMatch.watching.is_(True), Tender.closing_at > now)
    ).all()
    sent = 0
    for match, tender in rows:
        left = days_left(user, tender.closing_at, now)
        for mark, column in ((2, "reminded_2_at"), (7, "reminded_7_at")):
            if left <= mark and getattr(match, column) is None:
                send(
                    db, user, f"Closes in {left} day{'s' if left != 1 else ''}: {tender.title}"[:180],
                    [f"{tender.title} closes on {tender.closing_at:%d %b %Y at %H:%M} UTC.",
                     f"Buyer: {tender.organisation or 'not named'}.", f"Notice: {tender.url}"],
                    "/market/opportunities",
                )
                setattr(match, column, now)
                if mark == 2:
                    match.reminded_7_at = match.reminded_7_at or now
                sent += 1
                break
    db.commit()
    return sent


def run(db: Session) -> tuple[int, int]:
    """For every active reader in a market with a register: new matches, then reminders."""
    from app.alerts.matching import active_users

    alerted = reminded = 0
    for user in active_users(db):
        markets = set(user.profile.market_codes if user.profile else ())
        if not markets & {code for code, row in COVERAGE.items() if row["source"]}:
            continue
        alerted += alert_new(db, user)
        reminded += remind(db, user)
    return alerted, reminded

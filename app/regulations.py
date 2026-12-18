"""The regulation tracker: official notices with the date they take effect.

Only from official publishers whose terms allow our use, and only the dates
they state. Nothing here is read by a model or estimated.

Sources, as verified on 19 December 2026:

  GB  legislation.gov.uk, the National Archives' register of UK statutory
      instruments. Atom feed of newly published instruments; each one's own
      XML gives the date it was made and the date it comes into force.
      Open Government Licence v3.0 (stated in the site footer). robots.txt
      asks for a five-second crawl delay, which the polite client and the
      per-run cap keep to.

Left out, and why:

  PK  Federal Board of Revenue (fbr.gov.pk) lists new SROs on its home
      page, but its Terms of Use say permission must be secured from the
      FBR before hyperlinking to any of its contents. Not used until that
      permission exists (MORNING_REPORT.md, Needs Yazman).

A regulation whose coming-into-force date is in the future also appears in
What to watch next (`upcoming_for`).
"""

from __future__ import annotations

import datetime as dt
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.logging import get_logger

log = get_logger("regulations")

FEED = "https://www.legislation.gov.uk/new/uksi/data.feed"
SOURCE_NAME = "legislation.gov.uk"
LICENCE = "Open Government Licence v3.0"
#: New instruments read per run. Each costs one request at the site's
#: five-second crawl delay.
MAX_PER_RUN = 20

ATOM = "{http://www.w3.org/2005/Atom}"
UKM = "{http://www.legislation.gov.uk/namespaces/metadata}"

#: What each market has, said in the product: a source, or why not.
COVERAGE = {
    "GB": {"source": SOURCE_NAME, "licence": LICENCE, "note": None},
    "PK": {
        "source": None,
        "licence": None,
        "note": "The Federal Board of Revenue's terms require its permission before linking to its notices, so they are not shown until that permission is in place.",
    },
}


@dataclass
class Entry:
    ref: str
    number: str
    title: str
    summary: str
    url: str
    data_url: str
    made_on: dt.date | None
    subjects: list[str] = field(default_factory=list)


def _date(value: str | None) -> dt.date | None:
    if not value:
        return None
    try:
        return dt.date.fromisoformat(value[:10])
    except ValueError:
        return None


def parse_feed(content: bytes) -> list[Entry]:
    """The instruments in one page of the legislation.gov.uk Atom feed."""
    root = ET.fromstring(content)
    out: list[Entry] = []
    for entry in root.findall(f"{ATOM}entry"):
        ident = (entry.findtext(f"{ATOM}id") or "").strip()
        if "/id/" not in ident:
            continue
        ref = ident.split("/id/", 1)[1]  # uksi/2026/1362
        parts = ref.split("/")
        if len(parts) < 3:
            continue
        url = next(
            (link.get("href") for link in entry.findall(f"{ATOM}link") if link.get("rel") is None),
            f"https://www.legislation.gov.uk/{ref}",
        )
        made = entry.find(f"{UKM}CreationDate")
        out.append(
            Entry(
                ref=ref,
                number=f"S.I. {parts[1]}/{parts[2]}",
                title=(entry.findtext(f"{ATOM}title") or "").strip(),
                summary=(entry.findtext(f"{ATOM}summary") or "").strip(),
                url=url.replace("http://", "https://", 1),
                data_url=f"https://www.legislation.gov.uk/{ref}/made/data.xml",
                made_on=_date(made.get("Date") if made is not None else None),
                subjects=sorted({s.get("Value", "").strip().title() for s in entry.findall(f"{UKM}Subject") if s.get("Value")}),
            )
        )
    return out


def parse_instrument(content: bytes) -> tuple[dt.date | None, dt.date | None]:
    """The date an instrument was made and the earliest date it comes into force.

    An instrument can come into force in stages; the earliest stated date is
    the one a reader needs to know about first. No date stated means None,
    never a guess.
    """
    root = ET.fromstring(content)
    made = root.find(f".//{UKM}SecondaryMetadata/{UKM}Made")
    dates = [
        _date(node.get("Date"))
        for node in root.findall(f".//{UKM}SecondaryMetadata/{UKM}ComingIntoForce/{UKM}DateTime")
    ]
    dates = [d for d in dates if d is not None]
    return _date(made.get("Date") if made is not None else None), (min(dates) if dates else None)


def collect(db: Session, client=None) -> int:
    """Read the newest instruments and store the ones not yet held."""
    from app.models.workspace import Regulation
    from app.sources.http import PoliteClient

    own = client is None
    client = client or PoliteClient()
    stored = 0
    try:
        page = client.get(FEED, delay=5)
        if not page.ok or not page.content:
            log.warning("regulation feed unavailable", extra={"status": page.status, "error": page.error})
            return 0
        entries = parse_feed(page.content)
        held = set(db.scalars(select(Regulation.ref).where(Regulation.ref.in_([e.ref for e in entries]))))
        for entry in [e for e in entries if e.ref not in held][:MAX_PER_RUN]:
            detail = client.get(entry.data_url, delay=5)
            made, effective = (entry.made_on, None)
            if detail.ok and detail.content:
                try:
                    made_detail, effective = parse_instrument(detail.content)
                    made = made_detail or made
                except ET.ParseError:
                    pass
            db.add(
                Regulation(
                    country="GB", source=SOURCE_NAME, ref=entry.ref, number=entry.number,
                    title=entry.title[:500], summary=entry.summary[:2000] or None, url=entry.url,
                    issued_on=made, effective_on=effective, sectors=entry.subjects,
                )
            )
            stored += 1
        db.commit()
    finally:
        if own:
            client.close()
    return stored


def for_markets(db: Session, markets, upcoming_only: bool = False, today: dt.date | None = None, limit: int = 200):
    from app.models.workspace import Regulation

    today = today or dt.date.today()
    query = select(Regulation).where(Regulation.country.in_(list(markets)))
    if upcoming_only:
        query = query.where(Regulation.effective_on >= today).order_by(Regulation.effective_on, Regulation.number)
    else:
        query = query.order_by(Regulation.issued_on.desc().nullslast(), Regulation.id.desc())
    return list(db.scalars(query.limit(limit)))


def upcoming_for(db: Session, user, days: int = 14, today: dt.date | None = None) -> list:
    """Regulations taking effect in the window, as What to watch next events."""
    from app.watch_next import ScheduledEvent

    today = today or dt.date.today()
    markets = user.profile.market_codes if user.profile else ("PK",)
    end = today + dt.timedelta(days=days)
    return [
        ScheduledEvent(
            country=row.country,
            kind="regulation",
            title=f"{row.title} takes effect",
            date=row.effective_on,
            source_name=row.source,
            source_url=row.url,
            verified_on=(row.fetched_at.date() if row.fetched_at else today),
            note=row.number,
        )
        for row in for_markets(db, markets, upcoming_only=True, today=today)
        if row.effective_on and row.effective_on <= end
    ]

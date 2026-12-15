"""The daily pass over what a watched company publishes about itself.

Four collectors already existed and every one of them was a CLI command
nobody ran: the newsroom finder (`newsrooms`), the notice reader
(`notices`), the social account finder (`social`) and, now, the stock
exchange listing (`listings`). The worker scheduled none of them, so a
reader's competitors page said "we have no website for them" or "nothing
reported" forever, however many times the reader looked. This module is
what the worker runs, once a day, so that competitor intelligence arrives
without anybody at a terminal.

Order matters and is cheap-first:

1. homepages for companies that have none (one model call per reader);
2. PSX symbols, verified against the portal, and a source for each;
3. the company's own press feed, registered as a source;
4. its social accounts, as its own website declares them;
5. what its homepage and alerts page are saying right now.

Steps 2 and 3 only *register* sources. The collector reads them on its
own schedule, the analyser reads what it collected, and the timeline
writes what the articles said the company did -- the same road every
newspaper story travels, so a PSX filing and a Dawn report end up on the
same page with the same evidence rules.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.logging import get_logger
from app.models.enums import WatchStatus
from app.models.user import TrackedCompany

log = get_logger("company_pages")


@dataclass
class PassStats:
    websites: int = 0
    symbols: int = 0
    psx_sources: int = 0
    newsrooms: int = 0
    social_accounts: int = 0
    notices_new: int = 0
    companies: int = 0
    #: Typed companies given a scale, a type or a sector this pass.
    classified: int = 0
    skipped: list[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.skipped is None:
            self.skipped = []

    @property
    def total(self) -> int:
        return (
            self.websites + self.symbols + self.psx_sources
            + self.newsrooms + self.social_accounts + self.notices_new
        )

    def summary_line(self) -> str:
        return (
            f"{self.companies} companies: {self.websites} homepages, "
            f"{self.symbols} PSX symbols, {self.psx_sources} PSX sources, "
            f"{self.classified} classified, "
            f"{self.newsrooms} newsrooms, {self.social_accounts} social accounts, "
            f"{self.notices_new} new notices, {len(self.skipped)} skipped"
        )


def refresh_company_pages(db: Session, limit: int = 60) -> PassStats:
    """One pass over every confirmed company. Never raises for one company's
    sake: a site that is down today is reported and read tomorrow."""
    from app.competitors import discovery, listings, newsroom, notices
    from app.social import discovery as social_discovery
    from app.sources.http import PoliteClient

    stats = PassStats()

    stats.websites = discovery.fill_missing_websites(db)
    stats.symbols, stats.psx_sources = listings.refresh_all(db)
    # After the symbols: a company found on the exchange is a market leader
    # by rule, and the model is only asked about the rest.
    stats.classified = discovery.classify_named_all(db)
    # Filings the collector has already stored go straight on the timeline.
    listings.record_announcements(db)

    # A random `limit` of them: ordered by id, the companies past the
    # sixtieth were never refreshed, and the pass reported success.
    companies = list(
        db.scalars(
            select(TrackedCompany)
            .where(TrackedCompany.status == WatchStatus.CONFIRMED, TrackedCompany.enabled.is_(True))
            .order_by(func.random())
            .limit(limit)
        )
    )
    stats.companies = len(companies)

    with PoliteClient() as client:
        for company in companies:
            if not company.website:
                stats.skipped.append(f"{company.name}: no website")
                continue
            try:
                if newsroom.source_for(db, company) is None:
                    found = newsroom.refresh(db, company, client)
                    if found.ok:
                        stats.newsrooms += 1
                outcome = social_discovery.refresh(db, company, client)
                stats.social_accounts += len(outcome.found or [])
                reading = notices.collect(company, client=client)
                if reading.limitation:
                    stats.skipped.append(f"{company.name}: {reading.limitation}")
                else:
                    new, _showing = notices.store(db, company, reading.notices)
                    stats.notices_new += new
            except Exception as exc:  # noqa: BLE001 -- one company must not end the pass
                db.rollback()
                stats.skipped.append(f"{company.name}: {type(exc).__name__}: {exc}"[:200])
                log.warning(
                    "company pages: one company failed",
                    extra={"company": company.name, "detail": f"{type(exc).__name__}: {exc}"[:200]},
                )

    log.info("company pages finished", extra={"result": stats.summary_line()})
    return stats

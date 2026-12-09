"""What is working in a reader's favour, gathered from three places.

The product spends most of its words on what things cost. This is the
other column of the ledger, and it is built from rows that already exist
rather than from a model asked to find silver linings:

  savings       changes the estimator priced as lowering this business's
                costs -- the impact ledger's saving side, same dedup, same
                band, no midpoint
  tenders       reporting on the tenders topic that matched this reader,
                which is work to bid for
  disruptions   notices still showing on a watched company's own website
                that say its service is suspended or delayed -- a rival's
                failure is the reader's opening, and the company said it
                itself

Each is a list a reader can act on, and each is empty when there is
nothing, which is said rather than filled.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.competitors import notices as notices_module
from app.impact import ledger as impact_ledger
from app.models.enums import WatchStatus
from app.models.user import TrackedCompany, User
from app.users import feed as feed_module

WINDOW_CHOICES = (30, 90, 180, 365)
DEFAULT_WINDOW = 90


@dataclass
class Disruption:
    company: TrackedCompany
    notice: object


@dataclass
class Opportunities:
    ledger: object
    tenders: list = field(default_factory=list)
    tenders_total: int = 0
    disruptions: list[Disruption] = field(default_factory=list)


def window_for(days: int | None) -> int:
    return days if days in WINDOW_CHOICES else DEFAULT_WINDOW


def build(db: Session, user: User, days: int = DEFAULT_WINDOW, limit: int = 20) -> Opportunities:
    ledger = impact_ledger.build(db, user, window=dt.timedelta(days=days))

    # The window goes into the query, so the total and the list describe
    # the same set; filtering the page afterwards left the total all-time.
    since = dt.datetime.now(dt.UTC) - dt.timedelta(days=days)
    tenders, total = feed_module.browse(
        db, user, topic="tenders", limit=limit, since=since
    )

    disruptions: list[Disruption] = []
    companies = db.scalars(
        select(TrackedCompany)
        .where(TrackedCompany.user_id == user.id, TrackedCompany.status == WatchStatus.CONFIRMED)
        .order_by(TrackedCompany.name)
    )
    for company in companies:
        for notice in notices_module.recent_for_company(db, company, limit=5):
            if notice.gone_at is None:
                disruptions.append(Disruption(company=company, notice=notice))

    return Opportunities(
        ledger=ledger, tenders=tenders, tenders_total=total, disruptions=disruptions
    )

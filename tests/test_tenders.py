"""Open tenders (app/tenders.py): the buyer's closing date, plain word
matching, one alert per tender, reminders at 7 and 2 days."""

from __future__ import annotations

import datetime as dt
import json
from types import SimpleNamespace

from app import tenders

NOW = dt.datetime(2026, 12, 19, 9, 0, tzinfo=dt.UTC)

PACKAGE = json.dumps({
    "license": "http://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/",
    "releases": [
        {"ocid": "ocds-1", "id": "120484-2026", "date": "2026-12-18T15:16:51Z", "buyer": {"name": "University of Glasgow"},
         "tender": {"title": "Ventilation and Water Consultancy Services", "status": "active",
                    "tenderPeriod": {"endDate": "2027-01-20T12:00:00Z"},
                    "classification": {"description": "Engineering services"}}},
        {"ocid": "ocds-2", "id": "2", "tender": {"title": "No closing date", "status": "active"}},
        {"ocid": "ocds-3", "id": "3", "tender": {"title": "Withdrawn", "status": "cancelled",
                                                 "tenderPeriod": {"endDate": "2027-01-20T12:00:00Z"}}},
    ],
})


def test_only_open_tenders_with_a_stated_closing_date_are_kept() -> None:
    parsed = tenders.parse_package(PACKAGE)
    assert [p.ref for p in parsed] == ["ocds-1"]
    item = parsed[0]
    assert item.closes_at == dt.datetime(2027, 1, 20, 12, 0, tzinfo=dt.UTC)
    assert item.buyer == "University of Glasgow"
    assert item.url == "https://www.find-tender.service.gov.uk/Notice/120484-2026"


def test_terms_match_on_whole_words_only() -> None:
    tender = SimpleNamespace(title="Supply of diesel generators", extra={"description": "Fuel supports"}, sector=None)
    assert tenders.matched_term(tender, ["diesel"]) == "diesel"
    assert tenders.matched_term(tender, ["ports"]) is None, "'supports' is not 'ports'"


def _user(zone="Asia/Karachi"):
    return SimpleNamespace(id=1, profile=SimpleNamespace(timezone=zone, country="PK", market_codes=("GB",)))


def test_days_left_are_counted_on_the_business_calendar(monkeypatch) -> None:
    from zoneinfo import ZoneInfo

    import app.timezones as tz

    monkeypatch.setattr(tz, "zone_for", lambda user: ZoneInfo(user.profile.timezone))
    closes = dt.datetime(2026, 12, 21, 20, 0, tzinfo=dt.UTC)  # 01:00 on the 22nd in Karachi
    assert tenders.days_left(_user(), closes, NOW) == 3
    assert tenders.days_left(_user("Europe/London"), closes, NOW) == 2


class _Db:
    def __init__(self, rows):
        self.rows, self.committed = rows, 0

    def execute(self, _query):
        return SimpleNamespace(all=lambda: self.rows)

    def commit(self):
        self.committed += 1


def test_reminders_go_once_at_seven_days_and_once_at_two(monkeypatch) -> None:
    monkeypatch.setattr(tenders, "days_left", lambda user, closes, now=None: (closes.date() - now.date()).days)
    sent = []

    def send(db, user, subject, lines, link):
        sent.append(subject)

    tender = SimpleNamespace(title="Haulage framework", closing_at=NOW + dt.timedelta(days=6), organisation="Council", url="u")
    match = SimpleNamespace(reminded_7_at=None, reminded_2_at=None)
    db = _Db([(match, tender)])
    assert tenders.remind(db, _user(), send, NOW) == 1
    assert sent == ["Closes in 6 days: Haulage framework"]
    assert tenders.remind(db, _user(), send, NOW) == 0, "the 7-day reminder goes once"

    later = NOW + dt.timedelta(days=4, hours=1)
    assert tenders.remind(db, _user(), send, later) == 1
    assert sent[-1] == "Closes in 2 days: Haulage framework"
    assert tenders.remind(db, _user(), send, later) == 0


def test_a_tender_first_seen_two_days_out_gets_one_reminder_not_two(monkeypatch) -> None:
    monkeypatch.setattr(tenders, "days_left", lambda user, closes, now=None: 1)
    sent = []
    tender = SimpleNamespace(title="T", closing_at=NOW + dt.timedelta(days=1), organisation=None, url="u")
    match = SimpleNamespace(reminded_7_at=None, reminded_2_at=None)
    tenders.remind(_Db([(match, tender)]), _user(), lambda *a: sent.append(a[2]), NOW)
    assert len(sent) == 1 and match.reminded_7_at is not None and match.reminded_2_at is not None

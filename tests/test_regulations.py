"""The regulation tracker (app/regulations.py): official dates only.

The XML below has the shape legislation.gov.uk served on 19 December 2026,
cut down to the fields read.
"""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

from app import regulations

FEED = b"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:ukm="http://www.legislation.gov.uk/namespaces/metadata">
<entry>
  <id>http://www.legislation.gov.uk/id/uksi/2026/1362</id>
  <title>The Air Navigation (Restriction of Flying) (Prohibited Places) Regulations 2026</title>
  <link rel="self" href="http://www.legislation.gov.uk/id/uksi/2026/1362"/>
  <link href="http://www.legislation.gov.uk/uksi/2026/1362/made"/>
  <ukm:CreationDate Date="2026-12-16"/><ukm:Subject Value="CIVIL AVIATION"/>
  <summary>These Regulations impose restrictions on the flying of unmanned aircraft.</summary>
</entry>
<entry><id>http://www.legislation.gov.uk/search</id><title>not an instrument</title></entry>
</feed>"""

INSTRUMENT = b"""<?xml version="1.0" encoding="utf-8"?>
<Legislation xmlns:ukm="http://www.legislation.gov.uk/namespaces/metadata"><ukm:Metadata>
<ukm:SecondaryMetadata><ukm:Year Value="2026"/><ukm:Number Value="1362"/><ukm:Made Date="2026-12-16"/>
<ukm:ComingIntoForce><ukm:DateTime Date="2027-01-10" Time="00:00:00"/><ukm:DateTime Date="2026-12-24" Time="00:00:00"/></ukm:ComingIntoForce>
</ukm:SecondaryMetadata></ukm:Metadata></Legislation>"""

NO_DATE = b"""<?xml version="1.0" encoding="utf-8"?>
<Legislation xmlns:ukm="http://www.legislation.gov.uk/namespaces/metadata"><ukm:Metadata>
<ukm:SecondaryMetadata><ukm:Made Date="2026-12-16"/></ukm:SecondaryMetadata></ukm:Metadata></Legislation>"""


def test_the_feed_gives_number_title_made_date_and_subjects() -> None:
    entries = regulations.parse_feed(FEED)
    assert len(entries) == 1
    entry = entries[0]
    assert entry.ref == "uksi/2026/1362" and entry.number == "S.I. 2026/1362"
    assert entry.made_on == dt.date(2026, 12, 16)
    assert entry.subjects == ["Civil Aviation"]
    assert entry.url == "https://www.legislation.gov.uk/uksi/2026/1362/made"


def test_the_earliest_stated_date_of_effect_is_used() -> None:
    assert regulations.parse_instrument(INSTRUMENT) == (dt.date(2026, 12, 16), dt.date(2026, 12, 24))


def test_no_stated_date_means_no_date_never_a_guess() -> None:
    assert regulations.parse_instrument(NO_DATE) == (dt.date(2026, 12, 16), None)


def test_future_dates_reach_what_to_watch_next(monkeypatch) -> None:
    today = dt.date(2026, 12, 19)
    rows = [
        SimpleNamespace(country="GB", title="Rule A", effective_on=dt.date(2026, 12, 24), source="legislation.gov.uk",
                        url="https://x", number="S.I. 2026/1", fetched_at=None),
        SimpleNamespace(country="GB", title="Rule B", effective_on=dt.date(2027, 3, 1), source="legislation.gov.uk",
                        url="https://y", number="S.I. 2026/2", fetched_at=None),
    ]
    monkeypatch.setattr(regulations, "for_markets", lambda db, markets, upcoming_only, today: rows)
    user = SimpleNamespace(profile=SimpleNamespace(market_codes=("GB",)))
    events = regulations.upcoming_for(None, user, days=14, today=today)
    assert [e.title for e in events] == ["Rule A takes effect"]
    assert events[0].kind == "regulation" and events[0].source_url == "https://x"


def test_pakistan_says_why_it_has_no_source() -> None:
    assert regulations.COVERAGE["PK"]["source"] is None
    assert "permission" in regulations.COVERAGE["PK"]["note"]

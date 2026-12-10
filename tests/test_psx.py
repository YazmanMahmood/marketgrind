"""Reading a listed company's announcements off the PSX data portal.

The portal page is server-rendered: a title that names the company and its
symbol, and tables of dated announcements with a document behind each.
These tests use a cut-down copy of that markup, so they pass or fail on
our parsing and not on the exchange's uptime.
"""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

from app.competitors import listings
from app.sources.handlers import PsxSource, parse_psx_company_page
from app.sources.schema import SourceDef

PAGE = """<html><head><title>ILP - Stock quote for Interloop Limited - Pakistan Stock Exchange (PSX)</title></head>
<body>
<div id="announcements">
  <table><thead><tr><th>Date</th><th>Title</th><th>Document</th></tr></thead>
  <tbody>
    <tr><td>Oct 22, 2026</td><td>Financial Results for the 1st Quarter Ended September 30, 2026</td>
        <td><a href="/download/document/283121.pdf">View</a> <a href="/download/document/283121.pdf">PDF</a></td></tr>
    <tr><td>Oct 23, 2026</td><td>Material Information - Approval of CAPEX and BMR Budget for Apparel &amp; Hosiery Segments</td>
        <td><a href="/download/document/283200.pdf">View</a></td></tr>
    <tr><td>Sep 21, 2026</td><td>Notice of 34th Annual General Meeting</td><td>no document</td></tr>
  </tbody></table>
</div>
<table><tr><td>Oct 1, 2026</td><td>Something outside the announcements block</td>
  <td><a href="/download/document/1.pdf">PDF</a></td></tr></table>
</body></html>"""


def test_the_company_its_symbol_and_every_documented_row_are_read() -> None:
    company, symbol, rows = parse_psx_company_page(PAGE, "https://dps.psx.com.pk/company/ILP")

    assert company == "Interloop Limited"
    assert symbol == "ILP"
    assert [title for _, title, _ in rows] == [
        "Financial Results for the 1st Quarter Ended September 30, 2026",
        "Material Information - Approval of CAPEX and BMR Budget for Apparel & Hosiery Segments",
    ], "a row without a document has no identity and is skipped; rows outside the block are not announcements"
    when, _, url = rows[0]
    assert when == dt.datetime(2026, 10, 22, tzinfo=dt.UTC)
    assert url == "https://dps.psx.com.pk/download/document/283121.pdf"


class FakeResponse(SimpleNamespace):
    pass


class FakeClient:
    """Answers the company page with the fixture and every document with
    bytes that are not a PDF, so the body is the restated title alone."""

    def __init__(self) -> None:
        self.urls: list[str] = []

    def get(self, url, **_kwargs):
        self.urls.append(url)
        if url.endswith(".pdf"):
            return FakeResponse(ok=True, content=b"not a pdf", text="", status=200, elapsed_ms=1, error=None)
        return FakeResponse(ok=True, content=PAGE.encode(), text=PAGE, status=200, elapsed_ms=1, error=None)


def test_each_announcement_becomes_an_item_that_names_the_company() -> None:
    source = SourceDef(
        slug="psx-ilp", name="Interloop (PSX ILP)", domain="dps.psx.com.pk", tier="5",
        method="psx", page_url="https://dps.psx.com.pk/company/ILP",
    )
    outcome = PsxSource().fetch(source, FakeClient())

    assert outcome.ok
    assert len(outcome.items) == 2
    first = outcome.items[0]
    assert first.title.startswith("Interloop Limited (ILP): Financial Results")
    assert "Interloop Limited (ILP) announced to the Pakistan Stock Exchange" in first.body
    assert first.url == "https://dps.psx.com.pk/download/document/283121.pdf"
    assert first.published_at == dt.datetime(2026, 10, 22, tzinfo=dt.UTC)


def test_a_symbol_is_believed_only_when_the_portal_page_names_the_company() -> None:
    client = FakeClient()
    assert listings.page_names(client, "ILP", "Interloop Holdings")
    assert not listings.page_names(client, "ILP", "Nishat Mills"), "somebody else's page"
    assert not listings.page_names(client, "NML", "Interloop Holdings"), "the page says ILP, not NML"


DIRECTORY = """<table><tr><td><a href="/company/ILP" data-name="Interloop Limited" data-title="">ILP</a></td></tr>
<tr><td><a href="/company/ILP-DEC" data-name="Interloop Limited" data-title="">ILP-DEC</a></td></tr>
<tr><td><a href="/company/NML" data-name="Nishat Mills Limited">NML</a></td></tr>
<tr><td><a href="/company/SFL" data-name="Sapphire Fibres Limited">SFL</a></td></tr>
<tr><td><a href="/company/STML" data-name="Sapphire Textile Mills Limited">STML</a></td></tr>
<tr><td><a href="/company/JUBS" data-name="Jubilee Spinning &amp; Weaving Mills Ltd.">JUBS</a></td></tr></table>"""


def test_the_directory_lists_each_company_once_without_its_futures_contract() -> None:
    rows = listings.parse_directory(DIRECTORY)
    assert [r.symbol for r in rows] == ["ILP", "NML", "SFL", "STML", "JUBS"]
    assert rows[-1].name == "Jubilee Spinning & Weaving Mills Ltd."


def test_a_company_is_matched_to_its_listing_by_normalised_name() -> None:
    rows = listings.parse_directory(DIRECTORY)
    # "Limited" is noise; the exchange's spelling and the reader's agree.
    assert listings.match_listing("Nishat Mills", rows) == (rows[1], True)
    assert listings.match_listing("Sapphire Textile Mills", rows) == (rows[3], True)
    # "Holdings" and "Limited" are both noise to the normaliser, so the
    # reader's "Interloop Holdings" is the exchange's "Interloop Limited".
    assert listings.match_listing("Interloop Holdings", rows) == (rows[0], True)
    # A first-word match is offered only when it is the only one, and never
    # as exact: the caller must check the company page before believing it.
    listing, exact = listings.match_listing("Jubilee Spinning", rows)
    assert listing is rows[4] and not exact
    # "Sapphire" alone could be either Sapphire company, so it is nobody.
    assert listings.match_listing("Sapphire", rows) == (None, False)
    assert listings.match_listing("Masood Textile Mills", rows) == (None, False)


def test_an_announcement_title_names_its_kind() -> None:
    from app.models.enums import DevelopmentKind

    assert listings.kind_of("Financial Results for the 1st Quarter Ended September 30, 2026") is DevelopmentKind.FINANCIAL
    assert listings.kind_of("Material Information - Approval of CAPEX and BMR Budget") is DevelopmentKind.EXPANSION
    assert listings.kind_of("Appointment of Chairperson and Chief Executive Officer") is DevelopmentKind.HIRING
    assert listings.kind_of("Credit of Final Cash Dividend") is DevelopmentKind.FINANCIAL
    assert listings.kind_of("Video Recording of the Corporate Briefing Session") is DevelopmentKind.OTHER


def test_a_source_slug_and_page_follow_the_symbol() -> None:
    assert listings.slug_for("ilp") == "psx-ilp"
    assert listings.page_for("ILP") == "https://dps.psx.com.pk/company/ILP"

"""What a competitor says on its own front page.

Two real notices drove this, both from Pakistani couriers and both quoted
here as they were published:

  "Deliveries may be affected due to foggy conditions in the central and
   northern regions of Pakistan."

  "Due to some operational challenges in the following cities. You are
   requested to please don't push orders till further notice Mirpur Azad
   Kashmir, Rawalakot, Kotli, Muzaffarabad, Bagh ..."

The second is the most actionable thing published about that company all
week, and neither newsroom collection nor social collection can see it.

The test that matters most is the anti-fraud one. The same courier runs a
"beware of fake calls" banner in the same markup as the fog warning, and a
keyword test would file it as a disruption. A feed that cries wolf about
phishing advice is one somebody stops opening.

No database and no network: `extract` is pure, and `collect` is driven with
a stub client.
"""

from __future__ import annotations

from app.competitors.notices import (
    MIN_VISIBLE_TEXT,
    Notice,
    alerts_page,
    collect,
    extract,
    visible_text,
)

SITE = "https://courier.example/"
ALERTS = "https://courier.example/service_alerts"

FOG = (
    "Deliveries may be affected due to foggy conditions in the central and "
    "northern regions of Pakistan. Rest assured, the weather may slow us "
    "down, but it will not stop us."
)

FRAUD = (
    "Beware of fake calls or messages asking you to click on links, share "
    "payments, OTPs, or personal details. TCS never asks for such details. "
    "Our riders only call to confirm name &amp; address"
)

CITIES = (
    "Dear Customers, Due to some operational challenges in the following "
    "cities. You are requested to please don&#39;t push orders till further "
    "notice Mirpur Azad Kashmir, Pullandheri, Rawalakot, Tarakhel, Kotli, "
    "Muzaffarabad, Bagh, Bhimber. We are closely monitoring the situation."
)


def page(*blocks: str) -> str:
    return "<html><body>" + "".join(blocks) + "</body></html>"


# -- what counts as a notice -------------------------------------------------


def test_a_weather_disruption_is_caught() -> None:
    found = extract(page(f'<div class="alert-banner"><p>{FOG}</p></div>'), SITE)

    assert len(found) == 1
    assert "foggy conditions" in found[0].text
    assert found[0].url == SITE


def test_a_list_of_suspended_cities_is_caught_whole() -> None:
    """The cities are the entire value of this notice to a rival. Cutting it
    to a headline would throw away the only part anybody can act on."""
    found = extract(page(f'<div id="popup-modal">{CITIES}</div>'), SITE)

    assert len(found) == 1
    for city in ("Rawalakot", "Muzaffarabad", "Bhimber"):
        assert city in found[0].text, city


def test_anti_fraud_advice_is_not_a_disruption() -> None:
    """The one that makes this usable.

    It sits in the same banner markup as the fog warning, on the same site,
    and reads as operational to any keyword test -- "never asks", "do not
    share". Filing it as a disruption would put a permanent fixture at the
    top of a competitor's timeline and teach the reader to ignore the panel.
    """
    found = extract(page(f'<div class="notification-bar">{FRAUD}</div>'), SITE)

    assert found == []


def test_both_kinds_on_one_page_are_told_apart() -> None:
    """Exactly how the real site serves them."""
    found = extract(
        page(
            f'<div class="alert-banner"><p>{FOG}</p></div>',
            f'<div class="notification-bar">{FRAUD}</div>',
        ),
        SITE,
    )

    assert len(found) == 1
    assert "foggy" in found[0].text


def test_ordinary_page_furniture_is_not_a_notice() -> None:
    found = extract(
        page(
            '<div class="footer">Copyright 2026. All rights reserved.</div>',
            '<div class="nav-banner">Home Services Track Contact Careers</div>',
        ),
        SITE,
    )

    assert found == []


def test_a_label_is_too_short_to_be_a_notice() -> None:
    """"Alert", "Dismiss", "New". The markup says announcement; there is no
    announcement in it."""
    assert extract(page('<div class="alert">Delay</div>'), SITE) == []


def test_structure_is_required_as_well_as_wording() -> None:
    """Keywords alone would turn every page carrying the word "delay" into a
    disruption, and most of those are describing a policy."""
    html = page(f'<div class="terms-body"><p>{FOG}</p></div>')

    assert extract(html, SITE) == [], "no announcement markup, so not a notice"


def test_script_contents_are_never_read_as_text() -> None:
    html = page(f'<script>var banner = "{FOG}";</script>')

    assert extract(html, SITE) == []


# -- the same banner tomorrow ------------------------------------------------


def test_the_same_notice_rendered_differently_is_one_notice() -> None:
    """A banner re-rendered with different whitespace or casing on Tuesday is
    Monday's notice, and storing it twice would report a disruption that
    began twice."""
    monday = Notice(text=FOG, url=SITE)
    tuesday = Notice(text=f"  {FOG.upper()}  ", url=SITE)

    assert monday.fingerprint == tuesday.fingerprint


def test_two_different_notices_are_two_notices() -> None:
    assert Notice(FOG, SITE).fingerprint != Notice(CITIES, SITE).fingerprint


def test_the_same_notice_twice_on_one_page_is_recorded_once() -> None:
    """Sites repeat a banner in a desktop block and a mobile one."""
    found = extract(
        page(
            f'<div class="alert-desktop">{FOG}</div>',
            f'<div class="alert-mobile">{FOG}</div>',
        ),
        SITE,
    )

    assert len(found) == 1


# -- why nothing was found ---------------------------------------------------


class FakeResult:
    def __init__(self, text: str = "", ok: bool = True, error: str = "") -> None:
        self.text = text
        self.ok = ok
        self.error = error


class FakeClient:
    """One result for everything, or a different one per URL.

    `fetched` is the point of the second form: a test that an off-site link
    is not followed has to assert on what was requested, because the only
    visible difference is a request that should never have been made.
    """

    def __init__(
        self, result: FakeResult, pages: dict[str, FakeResult] | None = None
    ) -> None:
        self._result = result
        self._pages = pages or {}
        self.fetched: list[str] = []

    def get(self, url: str):
        self.fetched.append(url)
        return self._pages.get(url, self._result)


class Company:
    def __init__(self, website: str | None) -> None:
        self.name = "A Courier"
        self.website = website


def test_a_javascript_shell_is_not_reported_as_a_quiet_week() -> None:
    """The distinction this whole shape exists for.

    A client-rendered site answers 200 with script tags and an empty root
    div. Everything a reader sees arrives afterwards, from JavaScript we do
    not run. "No notice found" would mean "we did not see the page", and the
    two call for opposite responses: one is a product that cannot see, the
    other is a competitor having a quiet week.
    """
    shell = (
        '<html><head><script src="/app.js"></script></head>'
        '<body><div id="root"></div></body></html>'
    )
    reading = collect(Company(SITE), client=FakeClient(FakeResult(shell)))

    assert reading.notices == []
    assert "JavaScript" in reading.limitation


def test_a_real_page_with_no_banner_says_so_differently() -> None:
    quiet = page("<p>" + ("We deliver parcels across Pakistan. " * 30) + "</p>")
    reading = collect(Company(SITE), client=FakeClient(FakeResult(quiet)))

    assert reading.notices == []
    assert reading.limitation == "", "read properly; they are simply not saying anything"
    assert len(quiet) > MIN_VISIBLE_TEXT


def test_no_website_is_a_gap_in_what_we_hold_not_their_failure() -> None:
    reading = collect(Company(None))

    assert reading.notices == []
    assert "No website on file" in reading.limitation


def test_a_refusal_is_reported_rather_than_worked_around() -> None:
    reading = collect(
        Company(SITE),
        client=FakeClient(FakeResult("", ok=False, error="robots.txt disallows us")),
    )

    assert reading.notices == []
    assert "robots.txt" in reading.limitation


# -- markup somebody switched off --------------------------------------------


def test_a_banner_they_commented_out_is_not_something_they_are_saying() -> None:
    """The worst failure available to this module.

    A banner inside <!-- --> is one a developer took down without deleting.
    Stored, it is indistinguishable from a notice the company is really
    showing -- so the reader is told about a disruption that is over, with a
    link to a page that no longer mentions it. Both couriers this was built
    against carry commented-out banner markup.
    """
    html = page(f'<!-- <div class="alert-banner">{FOG}</div> -->')

    assert extract(html, SITE) == []


def test_a_comment_opener_inside_a_script_does_not_swallow_the_page() -> None:
    """Why scripts are stripped before comments and never the other way.

    `var open = "<!--";` is not a comment, but a comment pass run first
    cannot tell -- it would delete everything up to the page's next real
    comment, and the live banner sitting between the two would go with it.
    """
    html = page(
        '<script>var open = "<!--";</script>',
        f'<div class="alert-banner">{FOG}</div>',
        "<!-- a genuinely commented note -->",
    )

    found = extract(html, SITE)

    assert len(found) == 1, "the banner is between the two and must survive"
    assert "foggy" in found[0].text


# -- the page the alerts are actually on -------------------------------------


def test_the_alerts_page_is_found_from_a_header_link() -> None:
    """Leopards posts nothing on its homepage and everything on
    /service_alerts, linked from the header of every page."""
    html = page('<div class="service-alert"><a href="/service_alerts">Service Alerts</a></div>')

    assert alerts_page(html, SITE) == ALERTS


def test_a_privacy_notice_is_not_an_alerts_page() -> None:
    """Every site in the country has one in the footer, and it cannot contain
    a disruption. Following it would spend the single extra fetch we allow."""
    html = page('<a href="/privacy-notice">Privacy Notice</a>')

    assert alerts_page(html, SITE) == ""


def test_an_alerts_link_pointing_off_site_is_not_followed() -> None:
    """Following it would mean fetching whatever a competitor's page happens
    to point at, which is not something a reader asked us to do."""
    html = page('<a href="https://elsewhere.example/advisory">Advisory</a>')

    assert alerts_page(html, SITE) == ""


def test_a_company_that_posts_on_its_alerts_page_is_read_there() -> None:
    home = page(
        '<a href="/service_alerts">Service Alerts</a>',
        "<p>" + ("We deliver parcels across Pakistan. " * 30) + "</p>",
    )
    client = FakeClient(
        FakeResult("", ok=False),
        {SITE: FakeResult(home), ALERTS: FakeResult(page(f'<div class="alert-banner">{CITIES}</div>'))},
    )

    reading = collect(Company(SITE), client=client)

    assert len(reading.notices) == 1
    assert "Rawalakot" in reading.notices[0].text
    assert reading.alerts_page_read == ALERTS
    assert reading.notices[0].url == ALERTS, "the link must point where the notice is"


def test_the_same_notice_on_both_pages_is_recorded_once() -> None:
    """A site can run a banner and keep an archive of the same wording."""
    home = page(
        f'<div class="alert-banner">{FOG}</div>',
        '<a href="/service_alerts">Service Alerts</a>',
    )
    client = FakeClient(
        FakeResult("", ok=False),
        {SITE: FakeResult(home), ALERTS: FakeResult(page(f'<div class="alert-banner">{FOG}</div>'))},
    )

    assert len(collect(Company(SITE), client=client).notices) == 1


def test_a_homepage_with_no_alerts_link_costs_one_fetch() -> None:
    quiet = page("<p>" + ("We deliver parcels across Pakistan. " * 30) + "</p>")
    client = FakeClient(FakeResult(quiet))

    collect(Company(SITE), client=client)

    assert client.fetched == [SITE]


def test_a_lean_page_carrying_a_real_banner_is_read_not_dismissed() -> None:
    """Order matters: find the notices, then ask whether we saw the page.

    A site during a disruption can be mostly banner and little else. Asking
    "is there enough text here?" first would throw the notice away and
    report that we could not see a page we had just read correctly.
    """
    lean = page(f'<div class="alert-banner">{CITIES}</div>')
    assert len(visible_text(lean)) < MIN_VISIBLE_TEXT, "would have been called a shell"

    reading = collect(Company(SITE), client=FakeClient(FakeResult(lean)))

    assert len(reading.notices) == 1
    assert reading.limitation == ""


# -- the client we build is closed, and an unreadable site retires nothing ----


class ClosingClient(FakeClient):
    """A FakeClient that knows whether it was closed."""

    def __init__(self, result: FakeResult) -> None:
        super().__init__(result)
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    def close(self) -> None:
        self.closed = True


def test_a_client_built_for_one_reading_is_closed_afterwards(monkeypatch) -> None:
    """Built here and never closed, each reading leaked a connection pool."""
    from app.competitors import notices

    client = ClosingClient(FakeResult(page(f'<div class="alert-banner"><p>{FOG}</p></div>')))
    monkeypatch.setattr(notices, "PoliteClient", lambda *a, **k: client)

    reading = collect(Company(SITE))

    assert len(reading.notices) == 1
    assert client.closed


class _Rows:
    def __init__(self, rows):
        self.rows = rows

    def __iter__(self):
        return iter(self.rows)


def _run_notices_command(monkeypatch, reading):
    """Drive the CLI's notices command with one company and a canned reading.
    Returns what `store` was handed, and what was printed."""
    import argparse
    import contextlib

    from app import cli
    from app import db as app_db
    from app.competitors import notices
    from app.sources import http

    class FakeDb:
        def scalars(self, statement):
            return _Rows([Company(SITE)])

    @contextlib.contextmanager
    def scope():
        yield FakeDb()

    client = ClosingClient(FakeResult("", ok=False))
    stored: list = []
    monkeypatch.setattr(app_db, "session_scope", scope)
    monkeypatch.setattr(http, "PoliteClient", lambda *a, **k: client)
    monkeypatch.setattr(notices, "collect", lambda company, client=None: reading)
    monkeypatch.setattr(
        notices, "store", lambda db, company, found: stored.append(found) or (0, len(found))
    )

    assert cli.cmd_notices(argparse.Namespace()) == 0
    assert client.closed, "the command's own client is closed when it is done"
    return stored


def test_an_unreadable_site_does_not_retire_its_live_notices(monkeypatch, capsys) -> None:
    """`store` marks every notice it is not shown as gone. Handing it the
    empty reading from a site that did not answer marked a courier's live
    disruptions as over because their server was slow for a minute."""
    from app.competitors.notices import Reading

    stored = _run_notices_command(
        monkeypatch, Reading([], limitation="Their site could not be read: timed out.")
    )

    assert stored == [], "nothing was read, so nothing can be known to have gone"
    assert "could not be read" in capsys.readouterr().out


def test_a_clean_reading_is_stored_even_when_it_is_empty(monkeypatch) -> None:
    """The contrast: a page we read properly that carries no banner is how a
    disruption is learned to be over."""
    from app.competitors.notices import Reading

    stored = _run_notices_command(monkeypatch, Reading([]))

    assert stored == [[]]

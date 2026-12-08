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

from app.competitors.notices import MIN_VISIBLE_TEXT, Notice, collect, extract

SITE = "https://courier.example/"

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
    def __init__(self, result: FakeResult) -> None:
        self._result = result

    def get(self, _url: str):
        return self._result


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

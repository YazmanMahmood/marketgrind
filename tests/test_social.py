"""Social account discovery, and the line it will not cross.

Most of these tests are about what the engine refuses to do. §5 permits
collection only by lawful means and asks that a platform offering none be
reported rather than worked around, and the way that goes wrong is never a
dramatic decision -- it is a loose URL pattern turning a share button into a
competitor's account, or a name search quietly becoming the evidence.
"""

from __future__ import annotations

import datetime as dt
import pathlib

import pytest

from app.models.enums import SocialPlatform, SocialVerification
from app.social import discovery, platforms


class FakeCompany:
    """A tracked company with no database behind it."""

    def __init__(self, name="Lucky Cement", website="https://www.luckycement.com", id=1):
        self.id = id
        self.name = name
        self.website = website


class FakeResult:
    def __init__(self, url, text="", ok=True, disallowed=False):
        self.url = url
        self._text = text
        self.ok = ok
        self.disallowed = disallowed

    @property
    def text(self):
        return self._text


class FakeClient:
    """Serves canned pages and records every URL asked for.

    The recording is the point of one test below: a request to a social
    platform would show up here, and none ever should.
    """

    def __init__(self, pages: dict[str, str] | None = None, disallowed=False):
        self.pages = pages or {}
        self.disallowed = disallowed
        self.asked: list[str] = []

    def get(self, url, **kwargs):
        self.asked.append(url)
        if self.disallowed:
            return FakeResult(url, disallowed=True, ok=False)
        if url in self.pages:
            return FakeResult(url, self.pages[url])
        return FakeResult(url, ok=False)


# -- reading a URL -----------------------------------------------------------


@pytest.mark.parametrize(
    "url,platform,handle",
    [
        ("https://facebook.com/LuckyCementLtd", SocialPlatform.FACEBOOK, "LuckyCementLtd"),
        ("https://www.facebook.com/LuckyCementLtd/", SocialPlatform.FACEBOOK, "LuckyCementLtd"),
        ("https://instagram.com/luckycement", SocialPlatform.INSTAGRAM, "luckycement"),
        ("https://www.linkedin.com/company/lucky-cement", SocialPlatform.LINKEDIN, "lucky-cement"),
        ("https://twitter.com/LuckyCement", SocialPlatform.X, "LuckyCement"),
        ("https://x.com/LuckyCement", SocialPlatform.X, "LuckyCement"),
        ("https://www.youtube.com/@LuckyCement", SocialPlatform.YOUTUBE, "LuckyCement"),
        ("https://www.youtube.com/channel/UCabc123", SocialPlatform.YOUTUBE, "UCabc123"),
    ],
)
def test_an_account_page_is_recognised(url, platform, handle) -> None:
    parsed = platforms.parse(url)
    assert parsed is not None, url
    assert parsed[0].key is platform
    assert parsed[1] == handle


@pytest.mark.parametrize(
    "url",
    [
        # Share buttons. Every company site has them, and a loose pattern
        # turns each one into an account the company supposedly owns.
        "https://www.facebook.com/sharer/sharer.php?u=https://example.invalid",
        "https://twitter.com/intent/tweet?text=hello",
        "https://www.linkedin.com/shareArticle?mini=true",
        "https://www.facebook.com/share",
        # Platform furniture.
        "https://www.facebook.com/privacy",
        "https://www.youtube.com/results?search_query=cement",
        "https://www.youtube.com/watch?v=abc123",
        # A numeric Facebook id carries no handle we can attribute.
        "https://www.facebook.com/profile.php?id=10001",
        # Not a platform at all.
        "https://www.luckycement.com/contact",
        "https://brecorder.com/news/40012345",
    ],
)
def test_what_is_not_an_account_is_not_treated_as_one(url) -> None:
    assert platforms.parse(url) is None, url


def test_one_spelling_per_account() -> None:
    """Two URLs for one page have to reduce to one row."""
    first = platforms.parse("https://twitter.com/LuckyCement")
    second = platforms.parse("https://x.com/LuckyCement")
    assert first and second
    assert platforms.canonical_url(*first) == platforms.canonical_url(*second)


# -- what may lawfully be collected ------------------------------------------


#: What was true in December 2026, after checking each platform's own
#: documentation rather than assuming. Written down as a fixture because
#: these answers move -- X went pay-per-use in February 2026 -- and a
#: verdict nobody can date is a verdict nobody can re-check.
EXPECTED = {
    # Data API: an API key, a published quota, another channel's public
    # uploads. The only one that is open with nothing else attached.
    SocialPlatform.YOUTUBE: {"available": True, "needs_setup": False},
    # Business Discovery would be the lawful route -- free, but it wants an
    # Instagram Business account and a Facebook app of our own -- and is
    # not built. What is built is a guest reader behind INSTAGRAM_COLLECTION
    # (app/social/instagram.py), which is a switch, not availability.
    SocialPlatform.INSTAGRAM: {"available": False, "needs_setup": True},
    # Page Public Content Access exists; the App Review behind it is the
    # obstacle, so this stays unavailable until somebody passes it.
    SocialPlatform.FACEBOOK: {"available": False, "needs_setup": True},
    # Paid per read since February 2026. No free tier at any volume.
    SocialPlatform.X: {"available": False, "needs_setup": False},
    # Admin-only. A company's posts come back as an empty list unless you
    # administer that company's page. No route at any price.
    SocialPlatform.LINKEDIN: {"available": False, "needs_setup": False},
}


def test_every_platform_states_whether_collection_is_possible() -> None:
    """§5: do not assume a platform permits automated collection.

    A platform that claims a method exists has to say what it takes, and one
    that claims none has to say why. Silence in either direction reads as
    permission, and this product's whole position is that it does not guess
    about what it may lawfully do.
    """
    for platform in platforms.PLATFORMS:
        expected = EXPECTED[platform.key]

        assert platform.available is expected["available"], (
            f"{platform.label}'s availability has changed. If that is real, "
            "update EXPECTED and say what changed; if not, fix the table."
        )
        if not platform.available:
            assert platform.collection, f"{platform.label} must say why not"
        if expected["needs_setup"]:
            assert platform.setup, (
                f"{platform.label} needs setup before anything can be read "
                "from it, and a reader deciding where to spend an afternoon "
                "should be told what it is."
            )


def test_what_can_be_collected_today_without_paying() -> None:
    """Two of the five, and neither costs money.

    YouTube needs only a key. Instagram is read as a guest because the
    operator switch defaults on (the user's interim decision of 18 December
    2026). The other three are a paid API, an App Review that is refused
    more often than granted, and a switch that defaults off.
    """
    assert {p.key for p in platforms.collectable()} == {
        SocialPlatform.YOUTUBE,
        SocialPlatform.INSTAGRAM,
    }


# -- discovery ---------------------------------------------------------------

HOMEPAGE = """
<html><body>
  <a href="/about">About</a>
  <a href="https://www.facebook.com/sharer/sharer.php?u=x">Share</a>
  <a href="https://www.facebook.com/LuckyCementLtd">Facebook</a>
  <a href="https://twitter.com/LuckyCement">Twitter</a>
  <a href="https://www.linkedin.com/company/lucky-cement">LinkedIn</a>
  <a href="https://www.facebook.com/LuckyCementLtd">Facebook again, in the footer</a>
</body></html>
"""


def test_accounts_are_read_from_the_companys_own_page() -> None:
    found = discovery.accounts_in(HOMEPAGE, "https://www.luckycement.com/")
    assert {item.platform.key for item in found} == {
        SocialPlatform.FACEBOOK,
        SocialPlatform.X,
        SocialPlatform.LINKEDIN,
    }
    assert all(item.evidence_url == "https://www.luckycement.com/" for item in found)


def test_the_same_page_linked_twice_is_one_account() -> None:
    found = discovery.accounts_in(HOMEPAGE, "https://www.luckycement.com/")
    facebook = [i for i in found if i.platform.key is SocialPlatform.FACEBOOK]
    assert len(facebook) == 1


def test_a_share_button_never_becomes_an_account() -> None:
    found = discovery.accounts_in(HOMEPAGE, "https://www.luckycement.com/")
    assert not any("sharer" in item.url for item in found)


def test_discovery_never_contacts_a_platform() -> None:
    """The whole design in one assertion. Not one request leaves for
    facebook.com: we read the company's own site and nothing else."""
    client = FakeClient({"https://www.luckycement.com/": HOMEPAGE})
    outcome = discovery.discover(FakeCompany(), client)

    assert outcome.found
    for url in client.asked:
        assert platforms.for_url(url) is None, f"discovery fetched {url}"


def test_it_stops_at_the_first_page_that_answers() -> None:
    """A homepage is almost always enough, and a company's server should not
    be asked for five pages to establish that."""
    client = FakeClient({"https://www.luckycement.com/": HOMEPAGE})
    discovery.discover(FakeCompany(), client)
    assert len(client.asked) == 1


def test_a_company_with_no_website_is_reported_not_searched_for() -> None:
    """The rule that keeps this lawful: no site, no verified accounts. The
    alternative is searching a platform by name, which is both forbidden and
    a guess."""
    client = FakeClient()
    outcome = discovery.discover(FakeCompany(website=None), client)

    assert outcome.found == []
    assert not outcome.ok
    assert "no website" in outcome.limitation.lower()
    assert client.asked == []


def test_robots_is_obeyed_and_reported() -> None:
    client = FakeClient(disallowed=True)
    outcome = discovery.discover(FakeCompany(), client)

    assert outcome.found == []
    assert "automated readers" in outcome.limitation
    assert not outcome.ok


def test_finding_nothing_is_said_plainly() -> None:
    client = FakeClient(
        {"https://www.luckycement.com/": "<html><body>Hello</body></html>"}
    )
    outcome = discovery.discover(FakeCompany(), client)

    assert outcome.found == []
    assert "found no social accounts" in outcome.limitation
    assert "elsewhere" in outcome.limitation


def test_a_bare_domain_is_still_fetchable() -> None:
    client = FakeClient({"https://luckycement.com/": HOMEPAGE})
    outcome = discovery.discover(FakeCompany(website="luckycement.com"), client)
    assert outcome.found


# -- the signal that is never allowed to be the evidence ---------------------


def test_a_name_resembling_a_handle_is_not_verification() -> None:
    """`looks_like` exists and is deliberately not wired into storage.

    It is the exact reasoning a platform name-search would rest on: right
    often enough to be tempting, wrong often enough to put a stranger's
    posts into somebody's competitor report.
    """
    company = FakeCompany(name="Lucky Cement")
    assert discovery.looks_like(company, "luckycement")
    assert discovery.looks_like(company, "LuckyCementLtd")
    assert not discovery.looks_like(company, "fauji_cement")

    source = pathlib.Path("app/social/discovery.py").read_text(encoding="utf-8")
    storage = source.split("def store(")[1].split("def refresh(")[0]
    assert "looks_like" not in storage, (
        "looks_like has been wired into storage; a resemblance is not evidence"
    )


def test_a_declared_row_always_names_where_the_claim_came_from() -> None:
    found = discovery.accounts_in(HOMEPAGE, "https://www.luckycement.com/")
    for item in found:
        assert item.evidence_url
        assert "luckycement.com" in item.note


def test_the_model_refuses_to_call_an_unverified_row_verified() -> None:
    from app.models.social import CompanySocialProfile

    row = CompanySocialProfile(
        tracked_company_id=1,
        platform=SocialPlatform.FACEBOOK,
        handle="x",
        url="https://www.facebook.com/x",
        verification=SocialVerification.UNVERIFIED,
        discovered_at=dt.datetime.now(dt.UTC),
    )
    assert not row.is_verified
    row.verification = SocialVerification.DECLARED
    assert row.is_verified


# -- the client we build is closed ---------------------------------------------


class ClosingClient(FakeClient):
    def __init__(self, pages=None):
        super().__init__(pages)
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.close()

    def close(self):
        self.closed = True


def test_a_client_built_for_one_discovery_is_closed_afterwards(monkeypatch) -> None:
    """Built here and never closed, each discovery leaked a connection pool
    for the life of the worker."""
    from app.sources import http

    client = ClosingClient()
    monkeypatch.setattr(http, "PoliteClient", lambda *a, **k: client)

    outcome = discovery.discover(FakeCompany())

    assert outcome.found == []
    assert client.asked, "the company's own site was read"
    assert client.closed

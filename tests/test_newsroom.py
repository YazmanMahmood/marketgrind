"""Collecting a competitor's own announcements.

The free source: no key, no developer account, no platform to ask. These
tests are mostly about the two ways it could go wrong -- registering
somebody else's site as a company's newsroom, and claiming a feed that was
never proven.
"""

from __future__ import annotations

import pytest

from app.competitors import newsroom
from app.models.enums import SourceMethod


class FakeCompany:
    def __init__(self, name="Lucky Cement", website="https://www.luckycement.com", id=1):
        self.id = id
        self.name = name
        self.website = website


class FakeResult:
    def __init__(self, url, text="", ok=True):
        self.url = url
        self._text = text
        self.ok = ok

    @property
    def text(self):
        return self._text


class FakeClient:
    def __init__(self, pages=None):
        self.pages = pages or {}
        self.asked = []

    def get(self, url, **kwargs):
        self.asked.append(url)
        if url in self.pages:
            return FakeResult(url, self.pages[url])
        return FakeResult(url, ok=False)


class FakeReport:
    """What app/sources/discovery.investigate would return."""

    def __init__(self, best=None, allows=True, tried=()):
        self.best_feed = best
        self.robots_allows_us = allows
        self.tried = list(tried)


class FakeFeed:
    def __init__(self, url):
        self.url = url


HOMEPAGE = """
<html><body>
  <a href="/about-us">About us</a>
  <a href="/media/news">Media &amp; News</a>
  <a href="/careers">Careers</a>
  <a href="https://brecorder.com/news/40012345">Coverage of us</a>
  <a href="https://www.facebook.com/LuckyCementLtd">Facebook</a>
</body></html>
"""


# -- finding the newsroom ----------------------------------------------------


def test_a_press_page_is_found_on_the_companys_own_site() -> None:
    pages = newsroom.press_pages(HOMEPAGE, "https://www.luckycement.com/")
    assert pages
    assert pages[0] == "https://www.luckycement.com/media/news"


def test_announcements_outrank_vacancies() -> None:
    """Both are worth having and only one page is registered, so the one
    carrying product and expansion news has to win."""
    pages = newsroom.press_pages(HOMEPAGE, "https://www.luckycement.com/")
    assert "/media/news" in pages[0]
    assert "https://www.luckycement.com/careers" in pages
    assert pages.index("https://www.luckycement.com/careers") > 0


def test_somebody_elses_site_is_never_the_companys_newsroom() -> None:
    """The failure that would poison everything downstream.

    A "news" link pointing at Business Recorder is Business Recorder's page.
    Registering it as Lucky Cement's newsroom would file every company that
    newspaper writes about as a Lucky Cement announcement.
    """
    pages = newsroom.press_pages(HOMEPAGE, "https://www.luckycement.com/")
    assert all("luckycement.com" in page for page in pages)
    assert not any("brecorder" in page for page in pages)


def test_a_company_with_no_website_is_reported_not_guessed_at() -> None:
    found = newsroom.discover(FakeCompany(website=None), FakeClient())
    assert not found.ok
    assert "no website" in found.limitation.lower()


def test_a_proven_feed_is_preferred_to_a_page(monkeypatch) -> None:
    monkeypatch.setattr(
        newsroom.site,
        "investigate",
        lambda *a, **k: FakeReport(best=FakeFeed("https://luckycement.com/feed/")),
    )
    found = newsroom.discover(FakeCompany(), FakeClient())

    assert found.feed_url == "https://luckycement.com/feed/"
    assert found.method is SourceMethod.RSS
    assert found.ok


def test_without_a_feed_it_falls_back_to_the_press_page(monkeypatch) -> None:
    monkeypatch.setattr(newsroom.site, "investigate", lambda *a, **k: FakeReport())
    client = FakeClient({"https://luckycement.com/": HOMEPAGE})
    found = newsroom.discover(FakeCompany(), client)

    assert found.feed_url is None
    assert found.page_url == "https://luckycement.com/media/news"
    assert found.method is SourceMethod.HTML


def test_robots_is_obeyed_and_said_plainly(monkeypatch) -> None:
    monkeypatch.setattr(
        newsroom.site, "investigate", lambda *a, **k: FakeReport(allows=False)
    )
    found = newsroom.discover(FakeCompany(), FakeClient())

    assert not found.ok
    assert "asks automated readers not to" in found.limitation


def test_finding_nothing_names_the_domain_that_had_nothing(monkeypatch) -> None:
    monkeypatch.setattr(newsroom.site, "investigate", lambda *a, **k: FakeReport())
    client = FakeClient({"https://luckycement.com/": "<html>nothing here</html>"})
    found = newsroom.discover(FakeCompany(), client)

    assert not found.ok
    assert "luckycement.com" in found.limitation
    assert "no feed" in found.limitation


def test_what_was_tried_is_recorded(monkeypatch) -> None:
    """A failure somebody can read rather than one they have to reproduce.
    The courtesy sources.yaml already pays for every unsupported source."""
    monkeypatch.setattr(
        newsroom.site,
        "investigate",
        lambda *a, **k: FakeReport(tried=[("https://x.pk/feed", "404")]),
    )
    found = newsroom.discover(FakeCompany(), FakeClient())
    assert found.tried == ["https://x.pk/feed -> 404"]


# -- what gets registered ----------------------------------------------------


@pytest.mark.parametrize(
    "website,domain",
    [
        ("https://www.luckycement.com", "luckycement.com"),
        ("http://luckycement.com/", "luckycement.com"),
        ("luckycement.com", "luckycement.com"),
        ("https://www.luckycement.com/about", "luckycement.com"),
    ],
)
def test_a_website_reduces_to_one_domain(website, domain) -> None:
    assert newsroom.domain_of(FakeCompany(website=website)) == domain


def test_a_slug_marks_it_as_a_company_not_a_newspaper() -> None:
    """The admin source list is read by a person, and a company's newsroom
    sitting in it unlabelled reads as another publication."""
    slug = newsroom.slug_for(FakeCompany(), "luckycement.com")
    assert slug.startswith("co-")
    assert "lucky" in slug


def test_a_companys_own_account_ranks_below_a_newspaper() -> None:
    """First-party on what it announced, not neutral on its market. Where a
    newspaper and the company describe one event differently, the newspaper
    should win."""
    assert newsroom.CREDIBILITY < 90
    assert newsroom.TIER == "5"


def test_nothing_is_registered_when_nothing_was_found() -> None:
    found = newsroom.Newsroom(company_id=1, domain="x.pk", limitation="none found")
    assert newsroom.register(None, FakeCompany(), found) is None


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
    monkeypatch.setattr(
        newsroom.site, "investigate",
        lambda *a, **k: FakeReport(best=FakeFeed("https://www.luckycement.com/feed")),
    )

    found = newsroom.discover(FakeCompany())

    assert found.feed_url == "https://www.luckycement.com/feed"
    assert client.closed

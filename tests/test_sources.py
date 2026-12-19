"""Tests for the source configuration and the feed-discovery logic.

No network here. Discovery is tested against recorded bytes, which is the only
way to assert on it reliably -- a test that fetched a real Pakistani newspaper
would fail whenever that newspaper had a bad afternoon.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.models.enums import SourceMethod
from app.sources.discovery import find_declared_feeds, parse_feed
from app.sources.schema import SourceDef, SourceFile

RSS_BYTES = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <title>Business Recorder - Markets</title>
  <item>
    <title>OGRA raises petrol price by Rs9.5 per litre</title>
    <link>https://www.brecorder.com/news/40123456</link>
    <pubDate>Thu, 04 Dec 2026 06:30:00 +0500</pubDate>
  </item>
  <item>
    <title>SBP keeps policy rate unchanged at 11pc</title>
    <link>https://www.brecorder.com/news/40123457</link>
  </item>
</channel></rss>"""

#: An HTML error page served with a cheerful 200, which several sites do at
#: /feed. feedparser will "parse" it quite happily, so the check has to be
#: whether real entries came out -- not whether parsing threw.
HTML_PRETENDING_TO_BE_A_FEED = b"""<!doctype html>
<html><head><title>404 Not Found</title></head>
<body><h1>Page not found</h1><p>The page you requested does not exist.</p></body></html>"""


def test_a_real_feed_is_recognised() -> None:
    candidate = parse_feed(RSS_BYTES, "https://www.brecorder.com/feeds/markets")
    assert candidate is not None
    assert candidate.entries == 2
    assert "OGRA raises petrol price" in candidate.sample_titles[0]


def test_an_html_page_is_not_mistaken_for_a_feed() -> None:
    assert parse_feed(HTML_PRETENDING_TO_BE_A_FEED, "https://example.pk/feed") is None


def test_entries_without_a_link_do_not_count() -> None:
    headless = b"""<?xml version="1.0"?><rss version="2.0"><channel>
      <title>Empty</title><item><title>No link here</title></item>
    </channel></rss>"""
    assert parse_feed(headless, "https://example.pk/feed") is None


def test_garbage_does_not_raise() -> None:
    assert parse_feed(b"\x00\x01\x02 not xml at all", "https://example.pk/feed") is None


def test_declared_feeds_are_found_and_made_absolute() -> None:
    html = """<html><head>
      <link rel="alternate" type="application/rss+xml" title="RSS" href="/feeds/all">
      <link rel="alternate" type="application/atom+xml" href="https://cdn.x.pk/atom.xml">
      <link rel="alternate" type="application/json" href="/feed.json">
      <link rel="stylesheet" href="/style.css">
    </head><body></body></html>"""
    found = find_declared_feeds(html, "https://x.pk/")
    assert found == ["https://x.pk/feeds/all", "https://cdn.x.pk/atom.xml"]


# -- sources.yaml validation ------------------------------------------------


def _definition(**overrides) -> dict:
    base = {
        "slug": "brecorder-com",
        "name": "Business Recorder",
        "domain": "brecorder.com",
        "tier": "2",
        "method": "rss",
        "feed_url": "https://www.brecorder.com/feeds/markets",
        "enabled": True,
    }
    base.update(overrides)
    return base


def test_a_valid_definition_loads() -> None:
    source = SourceDef.model_validate(_definition())
    assert source.method == SourceMethod.RSS
    assert source.tier_rank == 20


def test_tier_rank_sorts_1_before_1b_before_2() -> None:
    ranks = [
        SourceDef.model_validate(_definition(tier=t, slug=f"s-{t}")).tier_rank
        for t in ("1", "1b", "2")
    ]
    assert ranks == sorted(ranks) and len(set(ranks)) == 3


def test_a_domain_must_be_a_bare_hostname() -> None:
    for bad in ("https://brecorder.com", "www.brecorder.com"):
        with pytest.raises(ValidationError):
            SourceDef.model_validate(_definition(domain=bad))


def test_an_enabled_rss_source_must_have_a_feed_url() -> None:
    """The check that stops a half-finished entry collecting nothing while
    looking perfectly healthy on the admin page."""
    with pytest.raises(ValidationError, match="no feed_url"):
        SourceFile.model_validate(
            {"version": 1, "sources": [_definition(feed_url=None)]}
        )


def test_an_enabled_html_source_must_have_a_page_url() -> None:
    with pytest.raises(ValidationError, match="no page_url"):
        SourceFile.model_validate(
            {
                "version": 1,
                "sources": [_definition(method="html", feed_url=None, page_url=None)],
            }
        )


def test_a_disabled_source_may_be_incomplete() -> None:
    """Sources with no feed stay in the file, switched off, with a note about
    what was tried -- so nobody repeats the investigation."""
    loaded = SourceFile.model_validate(
        {
            "version": 1,
            "sources": [
                _definition(enabled=False, feed_url=None, notes="No feed found. Tried /feed, /rss.")
            ],
        }
    )
    assert loaded.sources[0].enabled is False


def test_duplicate_slugs_are_rejected() -> None:
    with pytest.raises(ValidationError, match="duplicate slug"):
        SourceFile.model_validate(
            {"version": 1, "sources": [_definition(), _definition(name="Copy")]}
        )


def test_unknown_fields_are_rejected() -> None:
    """A typo in sources.yaml should be an error, not a setting that silently
    does nothing."""
    with pytest.raises(ValidationError):
        SourceDef.model_validate(_definition(feedurl="https://typo.example"))


# -- the generated file itself ----------------------------------------------


def test_the_real_sources_file_is_valid() -> None:
    """config/sources.yaml is generated, but it is also hand-editable, so it
    gets validated like any other input."""
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "config" / "sources.yaml"
    if not path.exists():
        pytest.skip("sources.yaml not generated yet (run: python -m app.cli verify-sources)")

    from app.sources.collector import load_source_file

    loaded = load_source_file(path)
    assert loaded.sources, "expected at least one source"

    # Every enabled source must be collectable, and every feed_url must look
    # like a URL someone actually fetched rather than a placeholder.
    for source in loaded.sources:
        if source.enabled:
            assert source.feed_url or source.page_url, source.slug
        if source.feed_url:
            assert source.feed_url.startswith("http"), source.slug


# -- the polite client is polite across clients -------------------------------


class FakeResponse:
    def __init__(
        self, url: str, text: str = "", status_code: int = 200, headers: dict | None = None
    ) -> None:
        self.url = url
        self.text = text
        self.content = text.encode()
        self.status_code = status_code
        # Lower-case keys, as httpx's case-insensitive headers answer them.
        self.headers = {"content-type": "text/plain", **(headers or {})}

    # What `PoliteClient._read` iterates: the body in pieces.
    def iter_bytes(self):
        for start in range(0, len(self.content), 1024):
            yield self.content[start : start + 1024]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return None


class FakeHttp:
    """Stands in for the httpx.Client inside a PoliteClient."""

    def __init__(
        self,
        pages: dict[str, str] | None = None,
        forbid: bool = False,
        redirects: dict[str, str] | None = None,
        validators: dict[str, dict[str, str]] | None = None,
        unchanged: set[str] | None = None,
    ) -> None:
        self.pages = pages or {}
        self.redirects = redirects or {}
        self.forbid = forbid
        self.asked: list[str] = []
        #: Headers sent with each request, in order, so a test can see what
        #: a conditional fetch asked.
        self.sent_headers: list[dict[str, str]] = []
        #: Response headers (etag, last-modified) a page answers with.
        self.validators = validators or {}
        #: Pages that answer 304 when asked conditionally.
        self.unchanged = unchanged or set()

    def _answer(self, url: str, headers: dict[str, str] | None = None) -> FakeResponse:
        if self.forbid:
            raise AssertionError(f"this client must not fetch anything, asked for {url}")
        self.asked.append(url)
        self.sent_headers.append(dict(headers or {}))
        if url in self.redirects:
            return FakeResponse(url, status_code=302, headers={"location": self.redirects[url]})
        conditional = headers and ("If-None-Match" in headers or "If-Modified-Since" in headers)
        if url in self.unchanged and conditional:
            return FakeResponse(url, status_code=304)
        if url in self.pages:
            return FakeResponse(url, self.pages[url], headers=self.validators.get(url))
        return FakeResponse(url, status_code=404)

    def get(self, url: str, timeout=None, headers=None):
        return self._answer(url, headers)

    def stream(self, method: str, url: str, timeout=None, headers=None):
        return self._answer(url, headers)

    def close(self) -> None:
        return None


def _stubbed(fake: FakeHttp, **kwargs):
    """A PoliteClient whose network is `fake`. The real httpx client it built
    is closed first so the test leaks nothing, and made-up hosts are not
    looked up."""
    from app.sources import http

    client = http.PoliteClient(**kwargs)
    client._client.close()
    client._client = fake
    client.resolve_hosts = False
    return client


@pytest.fixture
def clean_http():
    from app.sources import http

    http.reset()
    yield
    http.reset()


def test_two_clients_share_one_throttle(clean_http) -> None:
    """The worker runs collection, extraction and notice reading at once,
    each with its own client. "One request at a time per domain" has to hold
    across them, which means the gap a first client opens is one a second
    client waits out."""
    import time

    a = _stubbed(FakeHttp(), per_domain_delay=0.15, respect_robots=False)
    b = _stubbed(FakeHttp(), per_domain_delay=0.15, respect_robots=False)

    # Timed from the first request's start, which is what the throttle
    # counts from: timing from its end made the test fail whenever the
    # first request itself was slow on a loaded machine.
    started = time.monotonic()
    a.get("https://www.brecorder.com/feed", check_robots=False)
    b.get("https://www.brecorder.com/feed", check_robots=False)
    waited = time.monotonic() - started
    assert waited >= 0.14, f"the second client went straight through after {waited:.3f}s"

    # Different hosts never wait on each other, whichever client asks.
    started = time.monotonic()
    b.get("https://www.dawn.com/feed", check_robots=False)
    assert time.monotonic() - started < 0.1


def test_two_clients_share_one_robots_cache(clean_http) -> None:
    """A site's rules do not depend on which of our jobs is asking, and a
    second client fetching the same robots.txt is one request too many."""
    robots = "User-agent: *\nDisallow: /private\n"
    a = _stubbed(
        FakeHttp({"https://x.example/robots.txt": robots}),
        per_domain_delay=0, respect_robots=True,
    )
    assert a.is_allowed("https://x.example/public")
    assert not a.is_allowed("https://x.example/private")

    b = _stubbed(FakeHttp(forbid=True), per_domain_delay=0, respect_robots=True)
    assert not b.is_allowed("https://x.example/private")
    assert b.is_allowed("https://x.example/public")


def test_the_polite_client_closes_itself_as_a_context_manager() -> None:
    from app.sources import http

    with http.PoliteClient() as client:
        assert not client._client.is_closed
    assert client._client.is_closed


# -- conditional requests -------------------------------------------------------


FEED = "https://example.com/feed.xml"


def _feed_definition():
    from app.sources.schema import SourceDef

    return SourceDef(
        slug="example", name="Example", domain="example.com", tier="2",
        category="economy", language="en", method="rss", feed_url=FEED, enabled=True,
    )


def test_a_plain_fetch_sends_no_conditional_headers(clean_http) -> None:
    fake = FakeHttp(pages={FEED: "<rss/>"})
    client = _stubbed(fake, respect_robots=False, per_domain_delay=0)

    result = client.get(FEED, max_retries=0)

    assert result.ok and result.status == 200 and not result.not_modified
    assert "If-None-Match" not in fake.sent_headers[-1]
    assert "If-Modified-Since" not in fake.sent_headers[-1]


def test_a_200_carries_the_validators_the_server_sent(clean_http) -> None:
    fake = FakeHttp(
        pages={FEED: "<rss/>"},
        validators={FEED: {"etag": '"abc"', "last-modified": "Wed, 17 Dec 2026 06:00:00 GMT"}},
    )
    client = _stubbed(fake, respect_robots=False, per_domain_delay=0)

    result = client.get(FEED, max_retries=0)

    assert result.etag == '"abc"'
    assert result.last_modified == "Wed, 17 Dec 2026 06:00:00 GMT"


def test_known_validators_make_the_request_conditional(clean_http) -> None:
    fake = FakeHttp(pages={FEED: "<rss/>"})
    client = _stubbed(fake, respect_robots=False, per_domain_delay=0)

    client.get(FEED, max_retries=0, etag='"abc"', last_modified="Wed, 17 Dec 2026 06:00:00 GMT")

    sent = fake.sent_headers[-1]
    assert sent["If-None-Match"] == '"abc"'
    assert sent["If-Modified-Since"] == "Wed, 17 Dec 2026 06:00:00 GMT"


def test_a_304_is_a_success_with_nothing_in_it(clean_http) -> None:
    """Not a failure, not a redirect (which 304 is by number alone), and
    not a body: the document is the one we already have."""
    fake = FakeHttp(pages={FEED: "<rss/>"}, unchanged={FEED})
    client = _stubbed(fake, respect_robots=False, per_domain_delay=0)

    result = client.get(FEED, max_retries=0, etag='"abc"')

    assert result.ok is True
    assert result.status == 304
    assert result.not_modified is True
    assert result.content is None
    assert result.error is None
    # robots.txt is read first, as always; the feed itself is asked once.
    assert fake.asked.count(FEED) == 1, "a 304 must not be followed as a redirect"


def test_the_rss_handler_reports_an_unchanged_feed_as_unchanged(clean_http) -> None:
    from app.sources.handlers import RssSource
    from app.sources.schema import Validators

    fake = FakeHttp(pages={FEED: "<rss/>"}, unchanged={FEED})
    client = _stubbed(fake, respect_robots=False, per_domain_delay=0)

    outcome = RssSource().fetch(_feed_definition(), client, validators=Validators(etag='"abc"'))

    assert outcome.ok and outcome.not_modified and outcome.items == []
    assert outcome.status == 304 and outcome.error is None


def test_the_rss_handler_hands_back_new_validators(clean_http) -> None:
    from app.sources.handlers import RssSource

    feed = (
        "<rss><channel><item><title>A story</title>"
        "<link>https://example.com/a</link></item></channel></rss>"
    )
    fake = FakeHttp(pages={FEED: feed}, validators={FEED: {"etag": '"v2"'}})
    client = _stubbed(fake, respect_robots=False, per_domain_delay=0)

    outcome = RssSource().fetch(_feed_definition(), client)

    assert outcome.ok and len(outcome.items) == 1
    assert outcome.etag == '"v2"' and outcome.last_modified is None

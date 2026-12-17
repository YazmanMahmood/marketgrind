"""GDELT as a source, without calling GDELT.

Three rules matter and none is visible from the handler alone: the request
is never faster than one every five seconds, a hit is metadata and nothing
more, and a hit for an article a feed already brought in is the same
article -- the same canonical URL, so the same story -- rather than a
second copy under a worse source.

The recorded answer below is written in the `artlist` JSON shape the DOC
2.0 API documents (an `articles` list of url, title, seendate as
YYYYMMDDTHHMMSSZ, domain, language, sourcecountry). It is not a live
capture: on 17 December 2026 the API answered this machine with HTTP 429
and the sentence "Please limit requests to one every 5 seconds", which is
the rule the first test enforces.
"""

from __future__ import annotations

import datetime as dt
import json
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from app.business.industries import INDUSTRIES
from app.models.enums import SourceMethod, Urgency
from app.sources import gdelt
from app.sources.schema import FetchOutcome, RawItem, SourceDef

RECORDED = {
    "articles": [
        {
            "url": "https://www.dawn.com/news/1900001/lucky-cement-expands-pezu-plant",
            "url_mobile": "https://www.dawn.com/news/amp/1900001",
            "title": "Lucky Cement  expands Pezu plant",
            "seendate": "20261217T063000Z",
            "socialimage": "https://i.dawn.com/large/2026/12/plant.jpg",
            "domain": "www.dawn.com",
            "language": "English",
            "sourcecountry": "Pakistan",
        },
        {
            "url": "https://www.example-wire.com/2026/12/17/cement-story",
            "title": "Cement maker to raise capacity",
            "seendate": "20261217T054500Z",
            "domain": "example-wire.com",
            "language": "English",
            "sourcecountry": "United States",
        },
        {
            "url": "https://www.lemonde.fr/economie/cement",
            "title": "Un cimentier pakistanais",
            "seendate": "20261217T050000Z",
            "domain": "lemonde.fr",
            "language": "French",
            "sourcecountry": "France",
        },
        {"url": "", "title": "no url", "seendate": "bad", "domain": "x.com"},
        {
            "url": "https://www.dawn.com/news/1900001/lucky-cement-expands-pezu-plant",
            "title": "the same URL twice",
            "domain": "www.dawn.com",
            "language": "English",
        },
    ]
}


class FakeResult(SimpleNamespace):
    @property
    def text(self) -> str:
        return (self.content or b"").decode("utf-8")


class FakeClient:
    """Records every `get`, answers with whatever it was built with."""

    def __init__(self, body: str | None, status: int = 200) -> None:
        self.body = body
        self.status = status
        self.calls: list[tuple[str, dict]] = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        ok = self.status == 200 and self.body is not None
        return FakeResult(
            url=url, ok=ok, status=self.status,
            content=self.body.encode("utf-8") if self.body is not None else None,
            elapsed_ms=12, error=None if ok else f"HTTP {self.status}",
        )


def _definition(slug: str = "gdelt-company-7", name: str = "Lucky Cement (news search)") -> SourceDef:
    return SourceDef(
        slug=slug, name=name, domain=gdelt.DOMAIN, tier=gdelt.TIER, category="other",
        language="en", method="gdelt", enabled=True,
        feed_url=gdelt.url_for('"Lucky Cement"', gdelt.COMPANY_TIMESPAN),
        polite_delay_seconds=3,
    )


# -- manners ----------------------------------------------------------------------


def test_the_request_is_never_faster_than_one_in_five_seconds() -> None:
    """GDELT's own rule, in its own words on 17 December 2026: "Please limit
    requests to one every 5 seconds". The source row says three seconds;
    the handler asks the throttle for five anyway."""
    client = FakeClient('{"articles": []}')

    gdelt.GdeltSource().fetch(_definition(), client)

    (url, kwargs), = client.calls
    assert kwargs["delay"] == gdelt.MIN_GAP_SECONDS == 5.0
    assert url.startswith(gdelt.API)


def test_a_pass_takes_at_most_the_cap_of_search_sources() -> None:
    feeds = [SimpleNamespace(method=SourceMethod.RSS, slug=f"feed-{n}") for n in range(3)]
    searches = [SimpleNamespace(method=SourceMethod.GDELT, slug=f"gdelt-{n}") for n in range(5)]

    kept = gdelt.cap_per_pass(feeds + searches, cap=2)

    assert [s.slug for s in kept] == ["feed-0", "feed-1", "feed-2", "gdelt-0", "gdelt-1"]
    assert gdelt.cap_per_pass(feeds, cap=0) == feeds, "the cap never touches a feed"


# -- the answer -------------------------------------------------------------------


def test_the_recorded_answer_is_read_as_metadata_only() -> None:
    items = gdelt.parse(RECORDED, company_name="Lucky Cement")

    assert [item.url for item in items] == [
        "https://www.dawn.com/news/1900001/lucky-cement-expands-pezu-plant",
        "https://www.example-wire.com/2026/12/17/cement-story",
    ], "French is not read, a hit without a URL is nothing, a repeated URL is one"

    first = items[0]
    assert first.title == "Lucky Cement expands Pezu plant", "whitespace is collapsed"
    assert first.published_at == dt.datetime(2026, 12, 17, 6, 30, tzinfo=dt.UTC)
    assert first.body is None and first.summary_hint is None, "GDELT serves no text"
    assert first.extra == {
        "publisher_domain": "www.dawn.com",
        "language": "english",
        "source_country": "Pakistan",
        "company_name": "Lucky Cement",
    }
    assert "socialimage" not in str(first.extra), "no image URL is kept"


def test_a_date_that_is_not_a_date_is_none_not_today() -> None:
    assert gdelt._seen_at("bad") is None
    assert gdelt._seen_at(None) is None
    assert gdelt._seen_at("20261217T063000Z") == dt.datetime(2026, 12, 17, 6, 30, tzinfo=dt.UTC)


def test_the_handler_names_the_company_a_company_search_is_about() -> None:
    client = FakeClient(json.dumps(RECORDED))

    outcome = gdelt.GdeltSource().fetch(_definition(), client)

    assert outcome.ok and len(outcome.items) == 2
    assert all(item.extra["company_name"] == "Lucky Cement" for item in outcome.items)

    topics = gdelt.GdeltSource().fetch(
        _definition(slug="gdelt-pk-textile", name="Textiles topics, PK press (news search)"),
        FakeClient(json.dumps(RECORDED)),
    )
    assert all("company_name" not in item.extra for item in topics.items)


def test_a_sentence_instead_of_json_is_a_failure_that_says_so() -> None:
    """GDELT answers a bad query, or too many of them, with a sentence in
    the body and no useful status. That must be a recorded failure, not a
    crash and not an empty success."""
    client = FakeClient("Please limit requests to one every 5 seconds or contact ...")

    outcome = gdelt.GdeltSource().fetch(_definition(), client)

    assert not outcome.ok and outcome.items == []
    assert outcome.error.startswith("not JSON: Please limit requests")


def test_a_refusal_status_is_a_failure() -> None:
    outcome = gdelt.GdeltSource().fetch(_definition(), FakeClient(None, status=429))
    assert not outcome.ok and outcome.status == 429


# -- queries ----------------------------------------------------------------------


def test_a_company_is_searched_by_every_name_it_goes_by() -> None:
    company = SimpleNamespace(
        id=7, name='Lucky Cement "Limited"',
        aliases=[SimpleNamespace(alias="Lucky Cement"), SimpleNamespace(alias="LUCK"), SimpleNamespace(alias="  ")],
    )
    query = gdelt.company_query(company)
    assert query == '("Lucky Cement Limited" OR "Lucky Cement" OR "LUCK")', "quotes dropped, blanks dropped"

    alone = SimpleNamespace(id=8, name="TCS", aliases=[])
    assert gdelt.company_query(alone) == '"TCS"', "one name needs no group"
    assert gdelt.company_query(SimpleNamespace(id=9, name="AB", aliases=[])) == ""


def test_an_industry_is_searched_by_its_topics_in_its_countrys_press() -> None:
    textile = next(i for i in INDUSTRIES if i.slug == "textile")
    query = gdelt.topic_query(textile, "pk")

    assert query.endswith(" sourcecountry:pakistan")
    assert query.startswith("(") and " OR " in query
    for topic in textile.topics:
        for term in gdelt.TOPIC_TERMS.get(topic, ()):
            assert f'"{term}"' in query
    assert gdelt.topic_query(textile, "ZZ") == "", "a country GDELT has no name for is no source"


def test_every_launched_market_has_a_gdelt_country_name() -> None:
    from app.countries import launched_countries

    for country in launched_countries():
        assert country.code in gdelt.GDELT_COUNTRY, country.code


def test_the_request_url_asks_for_json_sorted_newest_first() -> None:
    url = gdelt.url_for('"Lucky Cement"', "3d")
    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == gdelt.API
    params = parse_qs(parts.query)
    assert params["query"] == ['"Lucky Cement"']
    assert params["mode"] == ["artlist"] and params["format"] == ["json"]
    assert params["timespan"] == ["3d"] and params["sort"] == ["datedesc"]
    assert int(params["maxrecords"][0]) <= 250


# -- filing under the publisher, and de-duplication -----------------------------------


class _Scalar:
    """A session that answers `scalar` from a script, in order."""

    def __init__(self, answers: list) -> None:
        self.answers = list(answers)
        self.added: list = []

    def scalar(self, statement):
        return self.answers.pop(0)

    def add(self, row) -> None:
        self.added.append(row)

    def flush(self) -> None:
        return None


def _search_source(**overrides):
    base = dict(id=50, slug="gdelt-company-7", method=SourceMethod.GDELT, tier_rank=60, credibility=30)
    base.update(overrides)
    return SimpleNamespace(**base)


def test_a_hit_from_a_configured_publisher_is_filed_under_that_publisher() -> None:
    from app.sources.collector import publisher_for

    dawn = SimpleNamespace(id=3, slug="dawn-com", method=SourceMethod.RSS, credibility=90)
    item = RawItem(url="https://www.dawn.com/news/1", title="x", extra={"publisher_domain": "www.dawn.com"})

    assert publisher_for(_Scalar([dawn]), _search_source(), item) is dawn


def test_a_hit_from_an_unknown_domain_stays_with_the_search_source() -> None:
    from app.sources.collector import publisher_for

    search = _search_source()
    item = RawItem(url="https://example-wire.com/a", title="x", extra={"publisher_domain": "example-wire.com"})

    assert publisher_for(_Scalar([None]), search, item) is search


def test_a_feeds_own_items_are_never_re_homed() -> None:
    from app.sources.collector import publisher_for

    feed = SimpleNamespace(id=3, slug="dawn-com", method=SourceMethod.RSS)
    item = RawItem(url="https://www.dawn.com/news/1", title="x", extra={"publisher_domain": "brecorder.com"})
    db = _Scalar([])

    assert publisher_for(db, feed, item) is feed
    assert db.answers == [], "no lookup was made"


def test_a_hit_for_an_article_a_feed_already_brought_is_the_same_article() -> None:
    """Dawn's feed stored the story at 06:10. GDELT reports it at 06:30 with
    a tracking parameter on the URL. Same canonical URL, same hash, so
    `store_item` sees it as a duplicate and stores nothing: one article,
    one story, no second copy under a worse source."""
    from app.sources import collector
    from app.sources.normalize import url_hash

    feed_url = "https://www.dawn.com/news/1900001/lucky-cement-expands-pezu-plant"
    hit_url = feed_url + "?utm_source=gdelt&utm_medium=api"
    assert url_hash(feed_url) == url_hash(hit_url)

    db = _Scalar([42])  # the feed's article id answers the url_hash lookup
    stats = collector.RunStats(run_id="run-gdelt")
    item = gdelt.parse(
        {"articles": [{"url": hit_url, "title": "Lucky Cement expands Pezu plant",
                       "domain": "www.dawn.com", "language": "English"}]}
    )[0]

    assert collector.store_item(db, _search_source(), item, stats) is None
    assert stats.duplicates_url == 1
    assert db.added == [], "nothing stored, nothing linked"


# -- what an unknown domain may not do ------------------------------------------------


def test_an_article_from_an_unknown_domain_is_never_an_immediate_alert() -> None:
    from app.alerts.send import worth_an_immediate

    def article(method: SourceMethod, urgency: Urgency = Urgency.HIGH, relevant: bool = True):
        return SimpleNamespace(
            effective_urgency=urgency, effective_relevant=relevant,
            source=SimpleNamespace(method=method),
        )

    assert worth_an_immediate(article(SourceMethod.RSS)) is True
    assert worth_an_immediate(article(SourceMethod.GDELT)) is False, "a search index vouches for nobody"
    assert worth_an_immediate(article(SourceMethod.RSS, urgency=Urgency.MEDIUM)) is False
    assert worth_an_immediate(article(SourceMethod.RSS, relevant=False)) is False


def test_the_search_source_is_the_lowest_tier_with_low_credibility() -> None:
    assert gdelt.TIER_RANK > 50, "after every newspaper, regulator and company page"
    assert gdelt.CREDIBILITY < 50


def test_a_fetch_outcome_from_gdelt_carries_no_validators() -> None:
    """Conditional requests are for feeds. A search answer is new each time."""
    outcome = gdelt.GdeltSource().fetch(_definition(), FakeClient('{"articles": []}'))
    assert isinstance(outcome, FetchOutcome)
    assert outcome.etag is None and outcome.last_modified is None and not outcome.not_modified


# -- registering ---------------------------------------------------------------------


class _Registry:
    """A session for `register_*`: finds a row by slug among what was added."""

    def __init__(self) -> None:
        self.rows: list = []

    class _Q:
        def __init__(self, rows, slug):
            self.hit = next((r for r in rows if r.slug == slug), None)

        def first(self):
            return self.hit

    def scalars(self, statement):
        slug = statement.whereclause.right.value
        return self._Q(self.rows, slug)

    def add(self, row) -> None:
        self.rows.append(row)


def test_a_topic_search_is_switched_off_where_nobody_reads() -> None:
    textile = next(i for i in INDUSTRIES if i.slug == "textile")
    db = _Registry()

    off = gdelt.register_topics(db, textile, "AE", has_readers=False)
    assert off is not None and off.enabled is False and off.slug == "gdelt-ae-textile"

    on = gdelt.register_topics(db, textile, "AE", has_readers=True)
    assert on is off, "the same row, switched on, not a second one"
    assert on.enabled is True
    assert on.method == SourceMethod.GDELT and on.tier == gdelt.TIER
    assert on.feed_url.startswith(gdelt.API)


def test_a_company_search_is_named_so_the_handler_can_read_the_company_back() -> None:
    company = SimpleNamespace(id=7, name="Lucky Cement", aliases=[], user=None)
    db = _Registry()

    row = gdelt.register_company(db, company)

    assert row.slug == "gdelt-company-7" and row.enabled is True
    assert gdelt.company_name_of(row) == "Lucky Cement"
    assert row.country == "PK", "no profile to read a market from, so the home market"

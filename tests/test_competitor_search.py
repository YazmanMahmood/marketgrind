"""Evidence-based competitor discovery, without a search, a model or a site.

The rules this path stands on, each held here:

  - the model may only pick companies that appear in the results it was
    handed, by index, and a name not in that result's text is dropped;
  - a homepage that does not name the company is rejected;
  - no suggestion is stored without an evidence URL;
  - the budget stops the search, and the outcome says so;
  - a name the reader rejected is never suggested again;
  - the model's recall is used only when the search returned nothing,
    is labelled unverified, and is never given a website.
"""

from __future__ import annotations

from types import SimpleNamespace

from app.competitors import discovery
from app.competitors import search as cs
from app.models.enums import CompanyRelationship, CompetitorType, EvidenceLevel, WatchStatus
from app.models.user import BusinessProfile, TrackedCompany, User
from app.sources import websearch
from app.sources.websearch import SearchHit


def _user() -> User:
    person = User(id=7, email="owner@chenab.pk", full_name="Saima", password_hash="x")
    person.profile = BusinessProfile(user_id=7, industry="textile", primary_city="Faisalabad", country="PK")
    return person


HITS = [
    SearchHit(
        title="Kohinoor Mills Limited | Textile manufacturer, Lahore",
        url="https://www.kohinoormills.com/about-us",
        snippet="Kohinoor Mills Limited makes yarn and fabric in Lahore.",
    ),
    SearchHit(
        title="Top 10 textile companies in Pakistan - Business Directory",
        url="https://directory.example/textile",
        snippet="A list of textile companies including Sapphire, Nishat and Gul Ahmed.",
    ),
    SearchHit(
        title="Chenab Weaving — Faisalabad",
        url="https://chenabweaving.example/",
        snippet="Chenab Weaving is a Faisalabad weaving mill.",
    ),
]


class ScriptedClient:
    def __init__(self, *replies: dict) -> None:
        self.replies = list(replies)
        self.asks: list[str] = []

    def complete(self, **kwargs):
        self.asks.append(kwargs["user"])
        data = self.replies.pop(0)
        return SimpleNamespace(ok=True, data=data, log_rows=lambda *a, **k: [])


class FakeProvider:
    name = "fake"
    cost_per_query = 1
    configured = True

    def __init__(self, hits_per_query: list[list[SearchHit]] | None = None) -> None:
        self.answers = list(hits_per_query or [])
        self.queries: list[str] = []

    def search(self, query, *, max_results=8, country=None):
        self.queries.append(query)
        return self.answers.pop(0) if self.answers else []


class FakeWeb:
    """Pages by URL; a URL not listed answers 404."""

    def __init__(self, pages: dict[str, str]) -> None:
        self.pages = pages
        self.fetched: list[str] = []

    def get(self, url, **kwargs):
        self.fetched.append(url)
        if url in self.pages:
            return SimpleNamespace(ok=True, status=200, url=url, text=self.pages[url])
        return SimpleNamespace(ok=False, status=404, url=url, text="")

    def close(self) -> None:
        return None


class Db:
    """Enough session for the ledger and the known-names query."""

    def __init__(self, rows=(), budget=(0, 0)) -> None:
        self.rows = list(rows)
        self.global_used, self.user_used = budget
        self.added: list = []
        self.flushed = 0

    def scalars(self, _stmt):
        # `_known_names` reads TrackedCompany rows; `charge` looks for a
        # ledger row and never finds one here, so each charge adds a row.
        text = str(_stmt)
        if "search_credits" in text:
            return SimpleNamespace(first=lambda: None)
        return iter(self.rows)

    def scalar(self, _stmt):
        # `budget_for` asks everyone's sum, then the reader's. Both include
        # what `charge` has added so far, read at query time because the
        # row is added before its `used` is set.
        spent = sum(
            int(getattr(row, "used", 0) or 0)
            for row in self.added
            if type(row).__name__ == "SearchCredit"
        )
        text = str(_stmt)
        if "user_id" in text:
            return self.user_used + spent
        return self.global_used + spent

    def add(self, row) -> None:
        self.added.append(row)

    def add_all(self, rows) -> None:
        return None

    def flush(self) -> None:
        self.flushed += 1

    def commit(self) -> None:
        return None


def _limits(monkeypatch, everyone: int = 900, each: int = 30) -> None:
    from app.config import get_settings

    base = get_settings()
    monkeypatch.setattr(
        websearch, "get_settings",
        lambda: base.model_copy(
            update={"search_monthly_credits": everyone, "search_monthly_credits_per_user": each}
        ),
    )


# -- picking only from the results ----------------------------------------------------


def test_a_pick_must_point_at_a_result_that_names_the_company() -> None:
    picks = cs.parse_picks(
        {"picks": [
            {"index": 1, "name": "Kohinoor Mills", "relationship": "direct", "confidence": 0.8, "reason": "Same products."},
            {"index": 2, "name": "Nishat", "relationship": "direct", "confidence": 0.7, "reason": "In the list."},
            {"index": 3, "name": "Al Karam", "relationship": "direct", "confidence": 0.9, "reason": "A guess."},
            {"index": 9, "name": "Kohinoor Mills", "relationship": "direct", "confidence": 0.5, "reason": "No such result."},
        ]},
        HITS,
    )
    assert [p.name for p in picks] == ["Kohinoor Mills", "Nishat"], (
        "Al Karam is not in result 3's text; index 9 does not exist"
    )
    assert picks[0].relationship is CompanyRelationship.COMPETITOR
    assert picks[0].competitor_type is CompetitorType.DIRECT


def test_relationships_map_to_the_vocabulary_the_product_has() -> None:
    picks = cs.parse_picks(
        {"picks": [
            {"index": 1, "name": "Kohinoor Mills", "relationship": "supplier"},
            {"index": 3, "name": "Chenab Weaving", "relationship": "dependency"},
        ]},
        HITS,
    )
    assert picks[0].relationship is CompanyRelationship.SUPPLIER
    assert picks[1].relationship is CompanyRelationship.OTHER
    assert picks[1].competitor_type is CompetitorType.UNKNOWN


def test_the_same_company_from_two_results_is_picked_once() -> None:
    twice = [HITS[0], SearchHit(title="Kohinoor Mills careers", url="https://jobs.example/k", snippet="Kohinoor Mills is hiring")]
    picks = cs.parse_picks(
        {"picks": [{"index": 1, "name": "Kohinoor Mills"}, {"index": 2, "name": "Kohinoor Mills"}]}, twice
    )
    assert len(picks) == 1


# -- the homepage must say the name ----------------------------------------------------


def test_a_homepage_that_does_not_name_the_company_is_rejected() -> None:
    web = FakeWeb({"https://www.kohinoormills.com/": "<html><title>Welcome</title><body>Textiles since 1953</body></html>"})
    proof = cs.verify_homepage(web, "https://www.kohinoormills.com/", ["Kohinoor Mills"])
    assert not proof.ok and "does not name" in proof.reason


def test_a_homepage_that_names_the_company_is_the_evidence() -> None:
    web = FakeWeb({"https://www.kohinoormills.com/": "<html><title>Kohinoor Mills Ltd</title><body><script>var x='Nishat'</script>Yarn</body></html>"})
    proof = cs.verify_homepage(web, "https://www.kohinoormills.com/", ["Kohinoor Mills"])
    assert proof.ok and proof.url == "https://www.kohinoormills.com/" and proof.title == "Kohinoor Mills Ltd"

    web = FakeWeb({"https://www.kohinoormills.com/": "<html><title>Home</title><body>Kohinoor Mills Limited, Lahore</body></html>"})
    assert cs.verify_homepage(web, "https://www.kohinoormills.com/", ["Kohinoor Mills"]).ok, "the body counts too"


def test_a_site_that_does_not_answer_is_rejected() -> None:
    proof = cs.verify_homepage(FakeWeb({}), "https://down.example/", ["Anyone"])
    assert not proof.ok and "404" in proof.reason


def test_the_homepage_is_the_site_root_of_the_result() -> None:
    assert cs.homepage_of("https://www.kohinoormills.com/about-us?x=1") == "https://www.kohinoormills.com/"
    assert cs.homepage_of("not a url") == ""


# -- the whole flow -----------------------------------------------------------------------


def test_only_what_the_homepage_proves_is_suggested(monkeypatch) -> None:
    _limits(monkeypatch)
    client = ScriptedClient(
        {"queries": ["textile mills faisalabad", "yarn manufacturers punjab", "weaving mills pakistan"]},
        {"picks": [
            {"index": 1, "name": "Kohinoor Mills", "relationship": "direct", "confidence": 0.8, "reason": "Same products."},
            {"index": 3, "name": "Chenab Weaving", "relationship": "direct", "confidence": 0.9, "reason": "Same city."},
        ]},
    )
    provider = FakeProvider([HITS, [], []])
    web = FakeWeb({
        "https://www.kohinoormills.com/": "<html><title>Kohinoor Mills Limited</title></html>",
        "https://chenabweaving.example/": "<html><title>Welcome</title><body>Fabrics</body></html>",
    })

    outcome = cs.discover(Db(), _user(), provider, client=client, web=web)

    assert outcome.queries == ["textile mills faisalabad", "yarn manufacturers punjab", "weaving mills pakistan"]
    assert outcome.credits_spent == 3 and outcome.hits == 3 and outcome.picks == 2
    assert [s.name for s in outcome.verified] == ["Kohinoor Mills"], "Chenab's page did not name it"
    kohinoor = outcome.verified[0]
    assert kohinoor.evidence_level is EvidenceLevel.VERIFIED
    assert kohinoor.website == "https://www.kohinoormills.com/"
    assert kohinoor.article_url == "https://www.kohinoormills.com/", "the page that proved it"
    assert kohinoor.article_title == "Kohinoor Mills Limited"
    assert web.fetched == ["https://www.kohinoormills.com/", "https://chenabweaving.example/"]


def test_the_budget_stops_the_search_and_says_so(monkeypatch) -> None:
    _limits(monkeypatch, everyone=900, each=30)
    client = ScriptedClient({"queries": ["a textile search", "another textile search", "a third textile search"]})
    provider = FakeProvider([HITS, HITS, HITS])

    outcome = cs.discover(Db(budget=(900, 0)), _user(), provider, client=client, web=FakeWeb({}))

    assert provider.queries == [], "not one search was run"
    assert outcome.credits_spent == 0 and outcome.verified == []
    assert "allowance for everyone is spent" in outcome.limitation


def test_the_search_stops_mid_way_when_the_reader_runs_out(monkeypatch) -> None:
    _limits(monkeypatch, everyone=900, each=2)
    client = ScriptedClient(
        {"queries": ["one textile search", "two textile search", "three textile search"]},
        {"picks": []},
    )
    provider = FakeProvider([HITS, HITS, HITS])

    outcome = cs.discover(Db(), _user(), provider, client=client, web=FakeWeb({}))

    assert len(provider.queries) == 2
    assert outcome.credits_spent == 2
    assert "this account's monthly search allowance is spent" in outcome.limitation


def test_a_name_the_reader_rejected_is_never_suggested_again(monkeypatch) -> None:
    _limits(monkeypatch)
    rejected = TrackedCompany(
        user_id=7, name="Kohinoor Mills", normalized_name="kohinoor mills", status=WatchStatus.REJECTED,
    )
    client = ScriptedClient(
        {"queries": ["textile mills faisalabad", "yarn manufacturers punjab", "weaving mills pakistan"]},
        {"picks": [{"index": 1, "name": "Kohinoor Mills", "relationship": "direct", "confidence": 0.8, "reason": "x"}]},
    )
    web = FakeWeb({"https://www.kohinoormills.com/": "<html><title>Kohinoor Mills</title></html>"})

    outcome = cs.discover(Db([rejected]), _user(), FakeProvider([HITS]), client=client, web=web)

    assert outcome.verified == []
    assert web.fetched == [], "a rejected name is not even fetched"


def test_without_a_provider_nothing_is_searched() -> None:
    outcome = cs.discover(Db(), _user(), None, client=ScriptedClient(), web=FakeWeb({}))
    assert outcome.verified == [] and "No web search provider" in outcome.limitation


def test_the_business_own_name_is_never_a_search() -> None:
    person = _user()
    person.company_name = "Chenab Weaving"
    client = ScriptedClient({"queries": ["chenab weaving reviews", "weaving mills faisalabad", "yarn suppliers punjab", "textile exporters pakistan"]})
    queries = cs.build_queries(Db(), person, client)
    assert "chenab weaving reviews" not in queries and len(queries) == 3


# -- storing ---------------------------------------------------------------------------------


class StoreDb(Db):
    def commit(self) -> None:
        self.committed = True


def test_nothing_is_stored_as_verified_without_an_evidence_url() -> None:
    db = StoreDb()
    careless = discovery.Suggestion(
        name="Kohinoor Mills", evidence_level=EvidenceLevel.VERIFIED, website="https://www.kohinoormills.com/",
    )
    proper = discovery.Suggestion(
        name="Sapphire Fibres", evidence_level=EvidenceLevel.VERIFIED,
        website="https://sapphire.example/", article_url="https://sapphire.example/", article_title="Sapphire Fibres",
    )

    assert discovery.store(db, _user(), [careless, proper]) == 1
    (row,) = db.added
    assert row.name == "Sapphire Fibres"
    assert row.evidence_level is EvidenceLevel.VERIFIED
    assert row.evidence_url == "https://sapphire.example/" and row.website == "https://sapphire.example/"


def test_the_models_recall_is_labelled_and_never_given_a_website() -> None:
    db = StoreDb()
    recalled = discovery.Suggestion(
        name="Nishat Mills", evidence_level=EvidenceLevel.UNVERIFIED, website="https://nishatmills.example/",
    )
    assert discovery.store(db, _user(), [recalled]) == 1
    (row,) = db.added
    assert row.evidence_level is EvidenceLevel.UNVERIFIED
    assert row.website is None, "a guessed domain under an unverified name reads as a fact"
    assert row.evidence_url is None


def test_the_recall_fallback_runs_only_when_corpus_and_search_gave_nothing(monkeypatch) -> None:
    from app.competitors import candidates

    monkeypatch.setattr(candidates, "from_corpus", lambda db, user: [])
    calls: list[str] = []

    verified = discovery.Suggestion(
        name="Kohinoor Mills", evidence_level=EvidenceLevel.VERIFIED,
        website="https://www.kohinoormills.com/", article_url="https://www.kohinoormills.com/",
    )
    monkeypatch.setattr(
        cs, "discover",
        lambda db, user, provider=None, client=None, web=None: SimpleNamespace(verified=[verified], limitation=None),
    )
    monkeypatch.setattr(discovery, "propose", lambda db, user, client=None: calls.append("propose") or [])

    found = discovery.suggest(Db(), _user(), client=ScriptedClient())
    assert [s.name for s in found] == ["Kohinoor Mills"]
    assert calls == [], "the search found a name, so recall was not asked"

    monkeypatch.setattr(
        cs, "discover",
        lambda db, user, provider=None, client=None, web=None: SimpleNamespace(verified=[], limitation="spent"),
    )
    found = discovery.suggest(Db(), _user(), client=ScriptedClient())
    assert found == [] and calls == ["propose"], "nothing from corpus or web: recall is asked, once"

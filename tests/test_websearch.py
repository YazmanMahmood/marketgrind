"""The web search provider and its budget, without a key or a network.

What is checked: the request carries the key in a header and asks for the
cheap search; a response is read into hits and nothing else; the budget
counts per reader and for everyone, and refuses when either is spent.
"""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

import pytest

from app.sources import websearch


class _Response(SimpleNamespace):
    def json(self):
        return self.payload


def test_the_request_is_a_basic_search_with_the_key_in_a_header(monkeypatch) -> None:
    seen: dict = {}

    def fake_post(url, **kwargs):
        seen["url"] = url
        seen.update(kwargs)
        return _Response(status_code=200, payload={"results": []})

    monkeypatch.setattr(websearch.httpx, "post", fake_post)
    provider = websearch.TavilyProvider(api_key="tvly-test-key")

    assert provider.search("cement suppliers lahore", max_results=8, country="Pakistan") == []

    assert seen["url"] == websearch.TAVILY_URL
    assert seen["headers"]["Authorization"] == "Bearer tvly-test-key"
    assert "tvly-test-key" not in seen["url"]
    body = seen["json"]
    assert body["search_depth"] == "basic", "one credit, not two"
    assert body["max_results"] == 8
    assert body["country"] == "pakistan"
    assert body["include_raw_content"] is False and body["include_answer"] is False
    assert provider.cost_per_query == 1


def test_a_response_becomes_hits_and_nothing_else() -> None:
    hits = websearch.parse_tavily(
        {
            "query": "x",
            "results": [
                {
                    "title": "Kohinoor  Mills — Home",
                    "url": "https://www.kohinoormills.com/",
                    "content": "Kohinoor Mills Limited is a textile company in Lahore.",
                    "score": 0.9,
                    "published_date": "Tue, 11 Mar 2025 17:00:00 GMT",
                    "raw_content": "<html>…</html>",
                },
                {"title": "", "url": "https://nothing.example/", "content": "no title"},
                {"title": "dup", "url": "https://www.kohinoormills.com/", "content": ""},
                {"title": "not a url", "url": "ftp://x", "content": ""},
            ],
        }
    )
    assert len(hits) == 1
    hit = hits[0]
    assert hit.title == "Kohinoor Mills — Home" and hit.url == "https://www.kohinoormills.com/"
    assert hit.snippet.startswith("Kohinoor Mills Limited")
    assert hit.published_at == dt.datetime(2025, 3, 11, 17, 0, tzinfo=dt.UTC)
    assert not hasattr(hit, "raw_content") and not hasattr(hit, "score")


def test_a_refusal_is_an_error_that_names_no_key(monkeypatch) -> None:
    monkeypatch.setattr(
        websearch.httpx, "post", lambda url, **kw: _Response(status_code=432, payload={})
    )
    provider = websearch.TavilyProvider(api_key="tvly-secret")
    with pytest.raises(websearch.SearchError) as caught:
        provider.search("anything")
    assert "plan limit" in str(caught.value)
    assert "tvly-secret" not in str(caught.value)


def test_without_a_key_there_is_no_provider(monkeypatch) -> None:
    from app.config import get_settings

    base = get_settings()
    monkeypatch.setattr(
        websearch, "get_settings",
        lambda: base.model_copy(update={"tavily_api_key": type(base.tavily_api_key)("")}),
    )
    assert websearch.get_provider() is None
    assert not websearch.TavilyProvider(api_key="").configured


# -- the budget ------------------------------------------------------------------------


class _Ledger:
    """Answers the two sums `budget_for` asks: everyone's, then this reader's."""

    def __init__(self, global_used: int, user_used: int) -> None:
        self.answers = [global_used, user_used]

    def scalar(self, statement):
        return self.answers.pop(0)


def _limits(monkeypatch, everyone: int, each: int) -> None:
    from app.config import get_settings

    base = get_settings()
    monkeypatch.setattr(
        websearch, "get_settings",
        lambda: base.model_copy(
            update={"search_monthly_credits": everyone, "search_monthly_credits_per_user": each}
        ),
    )


def test_the_budget_refuses_when_everyone_has_spent_the_month(monkeypatch) -> None:
    _limits(monkeypatch, everyone=900, each=30)
    budget = websearch.budget_for(_Ledger(global_used=900, user_used=3), user_id=7, provider="tavily")
    assert not budget.allows(1)
    assert budget.exhausted_by == "the monthly search allowance for everyone is spent"


def test_the_budget_refuses_when_this_reader_has_spent_theirs(monkeypatch) -> None:
    _limits(monkeypatch, everyone=900, each=30)
    budget = websearch.budget_for(_Ledger(global_used=100, user_used=30), user_id=7, provider="tavily")
    assert not budget.allows(1)
    assert budget.exhausted_by == "this account's monthly search allowance is spent"
    assert budget.global_left == 800 and budget.user_left == 0


def test_the_budget_allows_what_is_left(monkeypatch) -> None:
    _limits(monkeypatch, everyone=900, each=30)
    budget = websearch.budget_for(_Ledger(global_used=899, user_used=29), user_id=7, provider="tavily")
    assert budget.allows(1) and not budget.allows(2)
    assert budget.exhausted_by is None


def test_credits_are_counted_by_calendar_month() -> None:
    assert websearch.period_for(dt.datetime(2026, 12, 31, 23, 59, tzinfo=dt.UTC)) == "2026-12"
    assert websearch.period_for(dt.datetime(2027, 1, 1, 0, 0, tzinfo=dt.UTC)) == "2027-01"

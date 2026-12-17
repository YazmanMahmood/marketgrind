"""Finding posts through Google, via Gemini, without calling either.

The module's one network call is a grounded Gemini request, and its one
risk is the model writing a URL it did not see. `discover` takes a client
and a resolver, so the reply and the sources it was handed are both fakes
here, and the rule under test is what is kept, what is marked, and what is
thrown away.
"""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

from app.analysis.groq_client import LlmResult
from app.models.enums import SocialPlatform
from app.social import search

COMPANY = SimpleNamespace(
    id=1, name="Lucky Cement", sector="cement", head_office="Karachi", website=None
)


class FakeGemini:
    configured = True

    def __init__(self, data=None, sources=(), ok=True, error=None):
        self.data, self.sources, self.ok, self.error = data, list(sources), ok, error
        self.calls = []

    def complete(self, system, user, purpose, **kwargs):
        self.calls.append((user, kwargs))
        result = LlmResult(purpose=purpose, model="fake", started_at=dt.datetime.now(dt.UTC))
        result.ok, result.data, result.sources, result.error = self.ok, self.data, self.sources, self.error
        return result


# -- permalinks ---------------------------------------------------------------


def test_a_post_permalink_is_read_on_each_platform() -> None:
    assert search.parse_post("https://www.instagram.com/p/C9abcDEF12/") == (
        SocialPlatform.INSTAGRAM, None, "C9abcDEF12",
    )
    assert search.parse_post("https://www.instagram.com/luckycement/reel/C9abcDEF12/") == (
        SocialPlatform.INSTAGRAM, "luckycement", "C9abcDEF12",
    )
    assert search.parse_post("https://x.com/LuckyCementLtd/status/1865123456789012345") == (
        SocialPlatform.X, "LuckyCementLtd", "1865123456789012345",
    )
    assert search.parse_post("https://www.facebook.com/LuckyCementLtd/posts/pfbid0abc123xyz") == (
        SocialPlatform.FACEBOOK, "LuckyCementLtd", "pfbid0abc123xyz",
    )
    assert search.parse_post("https://www.facebook.com/photo/?fbid=1234567890&set=a.1") == (
        SocialPlatform.FACEBOOK, None, "1234567890",
    )


def test_a_profile_page_or_a_share_button_is_not_a_post() -> None:
    for url in (
        "https://www.instagram.com/luckycement/",
        "https://x.com/LuckyCementLtd",
        "https://www.facebook.com/LuckyCementLtd",
        "https://www.facebook.com/sharer/sharer.php?u=x",
        "https://www.youtube.com/watch?v=abc",
        "https://example.com/p/abcdef",
    ):
        assert search.parse_post(url) is None, url


# -- the model's list ---------------------------------------------------------


def test_only_real_permalinks_survive_and_each_once() -> None:
    payload = {
        "posts": [
            {"url": "https://www.instagram.com/p/C9abcDEF12/?igsh=track", "platform": "instagram",
             "account": "@luckycement", "text": "New plant at Pezu", "date": "2026-12-01", "by": True},
            {"url": "https://www.instagram.com/p/C9abcDEF12/", "text": "duplicate"},
            {"url": "https://www.instagram.com/luckycement/", "text": "a profile, not a post"},
            {"url": 12, "text": "not even a string"},
            "not a dict",
        ]
    }
    found = search.parse(payload, result_hosts={"instagram.com"})

    assert len(found) == 1
    post = found[0]
    assert post.post_id == "C9abcDEF12"
    assert post.url == "https://www.instagram.com/p/C9abcDEF12/", "tracking stripped"
    assert post.handle == "luckycement", "the @ is not part of a handle"
    assert post.published_at == dt.datetime(2026, 12, 1, tzinfo=dt.UTC)
    assert post.in_results is True


def test_a_url_the_search_did_not_surface_is_marked_as_the_models_own() -> None:
    payload = {"posts": [{"url": "https://x.com/LuckyCementLtd/status/1865123456789012345", "text": "x"}]}
    found = search.parse(payload, result_hosts={"instagram.com"})
    assert found[0].in_results is False


def test_an_unreadable_date_is_null_not_today() -> None:
    payload = {"posts": [{"url": "https://www.instagram.com/p/C9abcDEF12/", "date": "last week"}]}
    assert search.parse(payload, set())[0].published_at is None


def test_a_post_with_no_account_gets_the_placeholder_not_a_blank() -> None:
    payload = {"posts": [{"url": "https://www.instagram.com/p/C9abcDEF12/", "account": None}]}
    assert search.parse(payload, set())[0].handle == search.UNKNOWN_HANDLE


# -- the pass -----------------------------------------------------------------


def test_discover_asks_with_the_search_tool_and_resolves_sources() -> None:
    client = FakeGemini(
        data={"posts": [{"url": "https://www.instagram.com/p/C9abcDEF12/", "text": "hi"}]},
        sources=[{"title": "instagram.com", "uri": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc"}],
    )
    resolved = []

    def resolver(uri):
        resolved.append(uri)
        return "https://www.instagram.com/p/C9abcDEF12/"

    report = search.discover(COMPANY, client=client, resolver=resolver)

    assert report.ok and len(report.found) == 1
    assert report.found[0].in_results is True
    assert resolved == ["https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc"]
    user, kwargs = client.calls[0]
    assert kwargs["tools"] == search.GOOGLE_SEARCH_TOOL
    assert "Lucky Cement" in user and "instagram.com" in user


def test_a_failed_search_is_a_limitation_with_the_reason() -> None:
    client = FakeGemini(ok=False, error="rate limited: quota exceeded")
    report = search.discover(COMPANY, client=client, resolver=lambda uri: None)
    assert not report.ok
    assert "quota exceeded" in report.limitation


def test_an_empty_search_says_so_rather_than_failing() -> None:
    client = FakeGemini(data={"posts": []})
    report = search.discover(COMPANY, client=client, resolver=lambda uri: None)
    assert not report.ok
    assert "no post permalinks" in report.limitation


def test_nothing_is_asked_without_a_key() -> None:
    client = FakeGemini()
    client.configured = False
    report = search.discover(COMPANY, client=client)
    assert "No Gemini key" in report.limitation
    assert client.calls == []


def test_the_task_forbids_invented_urls() -> None:
    """The prompt is the first line of defence; the host check is the second."""
    assert "Never construct, guess or complete a URL" in search.TASK
    assert "Do not paraphrase" in search.TASK


# -- nothing is stored --------------------------------------------------------


def test_the_module_cannot_write_to_the_database() -> None:
    """The Gemini API terms forbid storing or analysing grounded results.
    The module once had `store`, `run` and `for_company`, all gone; this
    fails the moment any of them, or any session, comes back."""
    import inspect

    for name in ("store", "run", "for_company"):
        assert not hasattr(search, name), f"search.{name} would store grounded results"
    source = inspect.getsource(search)
    for forbidden in ("sqlalchemy", "session_scope", "db.add", "db.commit", "Session"):
        assert forbidden not in source, forbidden


def test_a_report_has_no_stored_count() -> None:
    """A field that counts what was stored is a promise to store."""
    assert not hasattr(search.Report(), "stored")

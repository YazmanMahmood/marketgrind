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
        "https://www.youtube.com/@luckycement",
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
    assert "no recent public posts" in report.limitation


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


# -- the live check ---------------------------------------------------------------


def _reset_limits(per_user: int = 5, everyone: int = 400) -> None:
    search.CHECKS_BY_USER.limit = per_user
    search.CHECKS_FOR_EVERYONE.limit = everyone
    search.CHECKS_BY_USER.reset()
    search.CHECKS_FOR_EVERYONE.reset()


def test_the_task_covers_five_platforms_and_asks_for_a_summary() -> None:
    for name in ("facebook.com", "instagram.com", "linkedin.com", "x.com", "youtube.com"):
        assert name in search.TASK, name
    assert '"summary"' in search.TASK
    assert "construct, guess or complete a URL" in search.TASK


def test_linkedin_and_youtube_permalinks_are_read() -> None:
    assert search.parse_post(
        "https://www.linkedin.com/posts/lucky-cement_cement-activity-7270000000000000000-AbCd/"
    ) == (SocialPlatform.LINKEDIN, "lucky-cement", "7270000000000000000")
    assert search.parse_post("https://www.linkedin.com/feed/update/urn:li:activity:7270000000000000001/") == (
        SocialPlatform.LINKEDIN, None, "7270000000000000001",
    )
    assert search.parse_post("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == (
        SocialPlatform.YOUTUBE, None, "dQw4w9WgXcQ",
    )
    assert search.parse_post("https://youtu.be/dQw4w9WgXcQ") == (SocialPlatform.YOUTUBE, None, "dQw4w9WgXcQ")
    assert search.parse_post("https://www.youtube.com/shorts/abc123XYZ_-") == (
        SocialPlatform.YOUTUBE, None, "abc123XYZ_-",
    )
    assert search.parse_post("https://www.linkedin.com/company/lucky-cement/") is None, "a page, not a post"


def _grounded(data, sources=(), entry='<div class="container">suggestions</div>', error=None, ok=True):
    client = FakeGemini(data=data, sources=sources, ok=ok, error=error)
    original = client.complete

    def complete(system, user, purpose, **kwargs):
        result = original(system, user, purpose, **kwargs)
        result.search_entry_point = entry
        result.search_queries = ["Lucky Cement instagram"]
        return result

    client.complete = complete
    return client


def test_a_check_hands_back_posts_the_summary_and_the_search_suggestions() -> None:
    _reset_limits()
    client = _grounded(
        {"posts": [{"url": "https://www.instagram.com/p/C9abcDEF12/", "platform": "instagram",
                    "account": "luckycement", "text": "New line.", "date": "2026-12-16", "by": True}],
         "summary": "Promoting a new line."},
        sources=[{"title": "ig", "uri": "https://www.instagram.com/p/C9abcDEF12/"}],
    )

    report = search.latest_posts(7, COMPANY, client=client, resolver=lambda uri: uri)

    assert report.ok and len(report.found) == 1 and report.found[0].in_results
    assert report.summary == "Promoting a new line."
    assert report.search_entry_point == '<div class="container">suggestions</div>'
    assert report.queries == ["Lucky Cement instagram"]
    assert report.checked_at is not None and not report.limited


def test_the_module_still_takes_no_session_for_a_check() -> None:
    import inspect

    assert "db" not in inspect.signature(search.latest_posts).parameters


def test_a_readers_daily_limit_is_a_message_not_a_search() -> None:
    _reset_limits(per_user=2)
    client = _grounded({"posts": [], "summary": ""})

    first = search.latest_posts(7, COMPANY, client=client, resolver=lambda uri: uri)
    second = search.latest_posts(7, COMPANY, client=client, resolver=lambda uri: uri)
    third = search.latest_posts(7, COMPANY, client=client, resolver=lambda uri: uri)

    assert not first.limited and not second.limited
    assert third.limited and third.limitation == search.LIMIT_MESSAGE
    assert len(client.calls) == 2, "the third click asked nothing"
    other = search.latest_posts(8, COMPANY, client=client, resolver=lambda uri: uri)
    assert not other.limited, "another reader's day is their own"


def test_everyones_daily_cap_stops_every_reader() -> None:
    _reset_limits(per_user=5, everyone=1)
    client = _grounded({"posts": [], "summary": ""})
    assert not search.latest_posts(7, COMPANY, client=client, resolver=lambda uri: uri).limited
    assert search.latest_posts(8, COMPANY, client=client, resolver=lambda uri: uri).limited


def test_a_429_from_the_provider_names_both_things_it_could_mean() -> None:
    """Google's 429 does not say whether the day is spent or the plan has no
    grounding at all, and on 18 December 2026 a free key got this on its
    first call of the day. "Try again tomorrow" would have been wrong every
    day; the message says both and what fixes the second."""
    _reset_limits()
    client = _grounded(None, ok=False, error="HTTP 429: RESOURCE_EXHAUSTED, exceeded your current quota")
    report = search.latest_posts(7, COMPANY, client=client, resolver=lambda uri: uri)
    assert report.limited and report.limitation == search.PROVIDER_LIMIT_MESSAGE
    assert report.found == []
    assert "billing" in report.limitation and "spent" in report.limitation


def test_a_retired_model_is_said_as_such_rather_than_as_a_limit() -> None:
    """gemini-2.5-flash answers new keys with this 404. Nothing about
    tomorrow changes it, so it must not read as a daily limit, and the
    operator is told which setting to change."""
    _reset_limits()
    client = _grounded(
        None,
        ok=False,
        error="HTTP 404: This model models/gemini-2.5-flash is no longer available to new users.",
    )
    report = search.latest_posts(7, COMPANY, client=client, resolver=lambda uri: uri)
    assert report.limited and report.limitation == search.MODEL_UNAVAILABLE_MESSAGE
    assert "GEMINI_GROUNDING_MODEL" in report.limitation


def test_the_in_process_cap_still_reads_as_the_daily_limit() -> None:
    """The one case where "tomorrow" is certainly true: this process counted
    the day's checks itself."""
    _reset_limits()
    client = _grounded({"posts": [], "summary": ""})
    for _ in range(search.CHECKS_BY_USER.limit):
        search.latest_posts(9, COMPANY, client=client, resolver=lambda uri: uri)
    report = search.latest_posts(9, COMPANY, client=client, resolver=lambda uri: uri)
    assert report.limited and report.limitation == search.LIMIT_MESSAGE


def test_nothing_found_is_said_without_a_summary() -> None:
    _reset_limits()
    client = _grounded({"posts": [], "summary": "They are very active."})
    report = search.latest_posts(7, COMPANY, client=client, resolver=lambda uri: uri)
    assert report.found == [] and report.summary == "", "no posts, no summary to label"
    assert "no recent public posts" in report.limitation and not report.limited

"""Reading a competitor's uploads, and refusing to read anything else.

The collector that exists because YouTube is the one platform of the five
that permits it. These tests cover the two things worth getting right: that
it spends the free quota as cheaply as it claims, and that a missing key, a
spent quota or a platform that forbids collection each produce a sentence
somebody can act on rather than an exception or a blank screen.
"""

from __future__ import annotations

import pytest

from app.models.enums import SocialPlatform, SocialVerification
from app.social import collect, platforms, youtube


class FakeResponse:
    def __init__(self, payload=None, status=200):
        self._payload = payload if payload is not None else {}
        self.status_code = status

    def json(self):
        return self._payload


CHANNEL = {
    "items": [
        {
            "id": "UC_lucky",
            "contentDetails": {"relatedPlaylists": {"uploads": "UU_lucky"}},
        }
    ]
}

UPLOADS = {
    "items": [
        {
            "snippet": {
                "title": "Lucky Cement opens Line 3",
                "description": "Our new production line at Pezu is live.",
                "publishedAt": "2026-11-14T09:30:00Z",
                "resourceId": {"videoId": "vid123"},
            }
        },
        {
            "snippet": {
                "title": "Results briefing",
                "description": "FY26 results.",
                "publishedAt": "2026-10-02T11:00:00Z",
                "resourceId": {"videoId": "vid456"},
            }
        },
    ]
}


#: `videos.list`. Counts arrive as strings, and a field the owner has hidden
#: is absent rather than zero -- vid456 has its likes hidden and its comments
#: turned off, which is an ordinary state and not an error.
STATISTICS = {
    "items": [
        {
            "id": "vid123",
            "statistics": {
                "viewCount": "18400",
                "likeCount": "612",
                "commentCount": "44",
            },
        },
        {"id": "vid456", "statistics": {"viewCount": "2100"}},
    ]
}


def fake_api(monkeypatch, responses: dict, calls: list | None = None):
    """Serve canned replies keyed by endpoint, recording every request."""

    def get(url, params=None, timeout=None):
        endpoint = url.rsplit("/", 1)[-1]
        if calls is not None:
            calls.append((endpoint, dict(params or {})))
        return responses.get(endpoint, FakeResponse(status=404))

    monkeypatch.setattr("httpx.get", get)


# -- the quota, which is what makes this affordable --------------------------


def test_a_pass_costs_three_units(monkeypatch) -> None:
    """Two to read the uploads, one to read their counts.

    It was two until engagement trends were built. The third is `videos.list`
    and it is what gives `app/social/engagement.py` anything to read -- the
    columns were there from the start and nothing filled them, so the
    arithmetic would have reported "no figures collected" forever.
    """
    fake_api(
        monkeypatch,
        {
            "channels": FakeResponse(CHANNEL),
            "playlistItems": FakeResponse(UPLOADS),
            "videos": FakeResponse(STATISTICS),
        },
    )
    result = youtube.collect("@LuckyCement", client=youtube.YouTubeClient(api_key="k"))

    assert result.ok
    assert result.units_spent == 3
    assert len(result.uploads) == 2
    # 10,000 units a day against three per company is why the quota is still
    # not the constraint on any realistic watchlist.
    assert 10_000 // result.units_spent > 1_000


def test_a_handle_is_resolved_by_handle_not_by_search(monkeypatch) -> None:
    """`search.list` would cost a hundred units and return a guess. The
    whole point of forHandle is that it costs one and returns the channel."""
    calls: list = []
    fake_api(
        monkeypatch,
        {"channels": FakeResponse(CHANNEL), "playlistItems": FakeResponse(UPLOADS)},
        calls,
    )
    youtube.collect("@LuckyCement", client=youtube.YouTubeClient(api_key="k"))

    endpoints = [endpoint for endpoint, _ in calls]
    assert "search" not in endpoints, "a search would cost 100 units and guess"
    assert calls[0][0] == "channels"
    assert calls[0][1]["forHandle"] == "LuckyCement"


def test_a_known_channel_id_skips_the_handle_lookup(monkeypatch) -> None:
    """Stored after the first pass precisely for this: a handle belongs to
    its owner and can change, a channel id cannot."""
    calls: list = []
    fake_api(
        monkeypatch,
        {"channels": FakeResponse(CHANNEL), "playlistItems": FakeResponse(UPLOADS)},
        calls,
    )
    youtube.collect(
        "@LuckyCement", channel_id="UC_lucky", client=youtube.YouTubeClient(api_key="k")
    )

    assert calls[0][1].get("id") == "UC_lucky"
    assert "forHandle" not in calls[0][1]


# -- what comes back ---------------------------------------------------------


def test_an_upload_carries_what_the_analysis_will_need(monkeypatch) -> None:
    fake_api(
        monkeypatch,
        {"channels": FakeResponse(CHANNEL), "playlistItems": FakeResponse(UPLOADS)},
    )
    result = youtube.collect("@LuckyCement", client=youtube.YouTubeClient(api_key="k"))
    first = result.uploads[0]

    assert first.video_id == "vid123"
    assert "Line 3" in first.title
    assert "Pezu" in first.description
    assert first.published_at.year == 2026
    assert first.url == "https://www.youtube.com/watch?v=vid123"


def test_an_item_with_no_video_id_is_skipped(monkeypatch) -> None:
    fake_api(
        monkeypatch,
        {
            "channels": FakeResponse(CHANNEL),
            "playlistItems": FakeResponse({"items": [{"snippet": {"title": "x"}}]}),
        },
    )
    result = youtube.collect("@LuckyCement", client=youtube.YouTubeClient(api_key="k"))
    assert result.ok
    assert result.uploads == []


# -- the states that are not failures ---------------------------------------


def test_no_key_is_reported_not_raised() -> None:
    result = youtube.collect("@LuckyCement", client=youtube.YouTubeClient(api_key=""))
    assert not result.ok
    assert "free" in result.limitation
    assert result.units_spent == 0


def test_a_spent_quota_says_so_and_says_when_it_resets(monkeypatch) -> None:
    """A 403 here is almost always the daily quota. Saying it resets at
    midnight Pacific is the difference between a bug report and a cup of
    tea."""
    fake_api(monkeypatch, {"channels": FakeResponse(status=403)})
    result = youtube.collect("@LuckyCement", client=youtube.YouTubeClient(api_key="k"))

    assert not result.ok
    assert "quota" in result.limitation
    assert "midnight" in result.limitation


def test_an_unknown_handle_is_said_plainly(monkeypatch) -> None:
    fake_api(monkeypatch, {"channels": FakeResponse({"items": []})})
    result = youtube.collect("@NoSuchCompany", client=youtube.YouTubeClient(api_key="k"))

    assert not result.ok
    assert "no channel" in result.limitation


def test_a_timeout_is_a_sentence_not_a_traceback(monkeypatch) -> None:
    import httpx

    def boom(*a, **k):
        raise httpx.TimeoutException("slow")

    monkeypatch.setattr("httpx.get", boom)
    result = youtube.collect("@LuckyCement", client=youtube.YouTubeClient(api_key="k"))

    assert not result.ok
    assert "did not answer" in result.limitation


def test_the_key_never_reaches_a_limitation_message(monkeypatch) -> None:
    """Error strings end up in logs and on the admin page."""
    fake_api(monkeypatch, {"channels": FakeResponse(status=403)})
    secret = "AIzaSyTESTKEYTESTKEYTESTKEY"
    result = youtube.collect("@x", client=youtube.YouTubeClient(api_key=secret))

    assert secret not in result.limitation
    assert secret not in repr(result)


# -- what may be collected from at all ---------------------------------------


class FakeProfile:
    def __init__(self, platform, verification=SocialVerification.DECLARED, handle="x"):
        self.platform = platform
        self.verification = verification
        self.handle = handle
        self.platform_account_id = None


def test_only_platforms_that_permit_it_are_collectable() -> None:
    """The collector asks `platforms.py` rather than holding its own
    opinion, so a change in a platform's terms is one line in one file."""
    allowed = {p.key for p in platforms.collectable()}
    assert SocialPlatform.YOUTUBE in allowed
    assert SocialPlatform.LINKEDIN not in allowed
    assert SocialPlatform.X not in allowed


def test_an_unverified_account_is_never_collected_from() -> None:
    """The rule the whole engine rests on. Collecting from an account
    nobody proved belongs to the company would put a stranger's posts into
    somebody's competitor report."""
    import inspect

    source = inspect.getsource(collect.collectable_profiles)
    assert "SocialVerification.DECLARED" in source


def test_a_forbidden_platform_is_reported_rather_than_skipped_quietly() -> None:
    """§5 asks for the limitation to be reported. A blank panel with no
    explanation is the failure mode this is written against."""
    report = collect.Report()
    profile = FakeProfile(SocialPlatform.LINKEDIN, handle="lucky-cement")
    report.note(profile, platforms.by_key(SocialPlatform.LINKEDIN).collection)

    assert report.skipped
    assert "linkedin/lucky-cement" in report.skipped[0]
    assert "forbid" in report.skipped[0]


@pytest.mark.parametrize(
    "stamp,year",
    [("2026-11-14T09:30:00Z", 2026), ("2026-11-14T09:30:00+00:00", 2026)],
)
def test_timestamps_are_read_as_aware_datetimes(stamp, year) -> None:
    parsed = youtube._parsed(stamp)
    assert parsed.year == year
    assert parsed.tzinfo is not None


def test_an_unreadable_timestamp_is_none_not_a_crash() -> None:
    assert youtube._parsed("not a date") is None
    assert youtube._parsed(None) is None

# -- the counts that make a trend possible -----------------------------------


def test_counts_are_read_and_attached_to_the_right_video(monkeypatch) -> None:
    """Keyed by id, not zipped. The API omits videos it cannot return -- a
    private or deleted one simply is not in the reply -- so pairing the
    answer against the request by position would shift every count onto the
    wrong video."""
    fake_api(
        monkeypatch,
        {
            "channels": FakeResponse(CHANNEL),
            "playlistItems": FakeResponse(UPLOADS),
            "videos": FakeResponse(STATISTICS),
        },
    )
    result = youtube.collect("@LuckyCement", client=youtube.YouTubeClient(api_key="k"))

    by_id = {upload.video_id: upload for upload in result.uploads}
    assert by_id["vid123"].view_count == 18_400
    assert by_id["vid123"].like_count == 612
    assert by_id["vid456"].view_count == 2_100


def test_a_hidden_count_stays_absent_rather_than_becoming_zero(monkeypatch) -> None:
    """An owner can hide likes and turn off comments. Both are ordinary
    states, and recording them as nought would hand the engagement
    arithmetic a figure nobody measured."""
    fake_api(
        monkeypatch,
        {
            "channels": FakeResponse(CHANNEL),
            "playlistItems": FakeResponse(UPLOADS),
            "videos": FakeResponse(STATISTICS),
        },
    )
    result = youtube.collect("@LuckyCement", client=youtube.YouTubeClient(api_key="k"))

    hidden = next(u for u in result.uploads if u.video_id == "vid456")
    assert hidden.like_count is None
    assert hidden.comment_count is None


def test_a_video_the_api_did_not_return_keeps_no_counts(monkeypatch) -> None:
    fake_api(
        monkeypatch,
        {
            "channels": FakeResponse(CHANNEL),
            "playlistItems": FakeResponse(UPLOADS),
            "videos": FakeResponse({"items": [STATISTICS["items"][0]]}),
        },
    )
    result = youtube.collect("@LuckyCement", client=youtube.YouTubeClient(api_key="k"))

    missing = next(u for u in result.uploads if u.video_id == "vid456")
    assert missing.view_count is None


def test_a_failed_statistics_call_does_not_lose_the_uploads(monkeypatch) -> None:
    """What a competitor announced is the thing this product is for. A
    statistics call that fails -- quota, most likely -- must not throw away
    the titles that already arrived."""
    fake_api(
        monkeypatch,
        {
            "channels": FakeResponse(CHANNEL),
            "playlistItems": FakeResponse(UPLOADS),
            "videos": FakeResponse(status=403),
        },
    )
    result = youtube.collect("@LuckyCement", client=youtube.YouTubeClient(api_key="k"))

    assert result.ok, "a missing count is not a failed collection"
    assert len(result.uploads) == 2
    assert all(upload.view_count is None for upload in result.uploads)


def test_counts_are_refreshed_on_a_second_pass() -> None:
    """The one thing here that is supposed to move. A view count frozen at
    whatever it was the day we first saw the video is not a trend, it is a
    fossil, and the arithmetic would be comparing the age of our rows."""
    from app.social.collect import _apply_counts

    class Row:
        view_count = 100
        like_count = 5
        comment_count = None

    class Upload:
        view_count = 900
        like_count = None
        comment_count = 12

    row = Row()
    _apply_counts(row, Upload())

    assert row.view_count == 900, "a moved count is taken"
    assert row.like_count == 5, "a count this pass did not return is left alone"
    assert row.comment_count == 12


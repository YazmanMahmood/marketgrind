"""Reading a public Instagram profile as a guest, without Instagram.

`instagram._read` is the one function that touches instaloader, and
`collect` takes it as an argument, so these tests hand it a reader that
returns posts or raises the exceptions instaloader raises. Instagram is
never contacted in the suite.

The rules that earn a test: nothing is read when the switch is off; a
refusal is a limitation and never an exception; a hidden count is nothing
known rather than zero; two profiles are never read back to back; and no
line of the module ever signs in.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest
from instaloader import exceptions as problems

from app.config import get_settings
from app.models.enums import SocialPlatform
from app.social import instagram, platforms, youtube

WHEN = dt.datetime(2026, 12, 15, 9, 30)


@pytest.fixture(autouse=True)
def fresh_pacing():
    instagram.reset_pacing()
    yield
    instagram.reset_pacing()


@pytest.fixture
def switched_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "instagram_collection", True)


@pytest.fixture
def switched_off(monkeypatch):
    monkeypatch.setattr(get_settings(), "instagram_collection", False)


def _posts():
    return [
        instagram.Post("C9abcDEF12", "New plant at Pezu opens Monday", WHEN, 120, 8),
        # A hidden like count arrives from `_read` already normalised to None.
        instagram.Post("C9xyzGHI34", "Our Ramadan offer", WHEN, None, 2, 4000, is_video=True),
    ]


def _reader(posts=None, *, private=False, raises=None):
    calls = []

    def read(handle, limit, timeout):
        calls.append((handle, limit, timeout))
        if raises is not None:
            raise raises
        return "6011647285", private, list(posts or [])

    read.calls = calls
    return read


# -- the switch ---------------------------------------------------------------


def test_nothing_is_read_unless_the_operator_allows_it(switched_off) -> None:
    read = _reader(_posts())
    result = instagram.collect("luckycement", reader=read, sleeper=lambda s: None)
    assert read.calls == []
    assert not result.ok and "INSTAGRAM_COLLECTION" in result.limitation


def test_instagram_is_unreadable_when_switched_off(switched_off) -> None:
    platform = platforms.by_key(SocialPlatform.INSTAGRAM)
    assert not platforms.readable(platform)
    assert "switched off" in platforms.limitation_for(platform)
    assert platform not in platforms.collectable()


def test_instagram_is_readable_when_switched_on(switched_on) -> None:
    platform = platforms.by_key(SocialPlatform.INSTAGRAM)
    assert platforms.readable(platform)
    assert platform in platforms.collectable()


def test_the_module_never_signs_in() -> None:
    """A signed-in session reaches more and is what Instagram bans. The
    source is read rather than the behaviour mocked, because the thing to
    rule out is a code path, not a call."""
    source = Path(instagram.__file__).read_text(encoding="utf-8")
    body = source.split('"""', 2)[2]  # past the module docstring, which may name it
    for forbidden in (".login(", "load_session", "test_login", "two_factor", "password"):
        assert forbidden not in body, f"{forbidden} appears in instagram.py"


# -- reading ------------------------------------------------------------------


def test_posts_are_read_with_id_link_caption_date_and_counts(switched_on) -> None:
    result = instagram.collect("luckycement", reader=_reader(_posts()), sleeper=lambda s: None)
    assert result.ok and result.account_id == "6011647285"
    first = result.posts[0]
    assert first.post_id == "C9abcDEF12"
    assert first.url == "https://www.instagram.com/p/C9abcDEF12/"
    assert first.title == "" and first.description == "New plant at Pezu opens Monday"
    assert first.published_at == WHEN
    assert first.like_count == 120 and first.comment_count == 8 and first.view_count is None


def test_a_hidden_like_count_is_nothing_known_not_zero() -> None:
    assert instagram._count(-1) is None
    assert instagram._count(0) == 0
    assert instagram._count(None) is None
    assert instagram._count("17") == 17


def test_a_naive_instagram_time_is_read_as_utc() -> None:
    stamped = instagram._utc(dt.datetime(2026, 12, 15, 9, 30))
    assert stamped is not None and stamped.tzinfo is dt.UTC


def test_an_instagram_post_and_a_youtube_upload_present_the_same_surface() -> None:
    """`collect.store` reads one shape; a third branch there would be the
    place the next bug lives."""
    upload = youtube.Upload("v1", "A title", "A description", WHEN)
    post = _posts()[1]
    for attribute in ("post_id", "url", "title", "description", "published_at",
                      "view_count", "like_count", "comment_count"):
        assert hasattr(upload, attribute) and hasattr(post, attribute), attribute
    assert post.view_count == 4000 and post.like_count is None


# -- refusals are limitations -------------------------------------------------


def test_a_private_profile_is_said_to_be_private(switched_on) -> None:
    result = instagram.collect("mapleleafcement", reader=_reader(private=True), sleeper=lambda s: None)
    assert not result.ok and "private" in result.limitation
    assert result.account_id == "6011647285", "the id is still worth keeping"


def test_login_required_for_posts_reads_as_private_too(switched_on) -> None:
    raised = problems.LoginRequiredException(
        "Login required to access the posts of private profile mapleleafcement."
    )
    result = instagram.collect("mapleleafcement", reader=_reader(raises=raised), sleeper=lambda s: None)
    assert "private" in result.limitation


def test_a_sign_in_wall_is_reported_and_not_climbed(switched_on) -> None:
    raised = problems.LoginRequiredException("Login required to access whether a profile is a business account.")
    result = instagram.collect("luckycement", reader=_reader(raises=raised), sleeper=lambda s: None)
    assert "sign-in" in result.limitation and "signs in" in result.limitation


def test_an_account_that_does_not_exist_is_said_plainly(switched_on) -> None:
    raised = problems.ProfileNotExistsException("Profile nobodyhere does not exist.")
    result = instagram.collect("nobodyhere", reader=_reader(raises=raised), sleeper=lambda s: None)
    assert result.limitation == "Instagram has no account named @nobodyhere."


@pytest.mark.parametrize(
    "raised",
    [
        problems.TooManyRequestsException("429 Too Many Requests"),
        problems.ConnectionException("401 Unauthorized - \"fail\" status, message \"Please wait a few minutes before you try again.\""),
    ],
)
def test_throttling_is_a_limitation_not_a_retry(switched_on, raised) -> None:
    read = _reader(raises=raised)
    result = instagram.collect("luckycement", reader=read, sleeper=lambda s: None)
    assert "throttling" in result.limitation and "next pass" in result.limitation
    assert len(read.calls) == 1, "one attempt; a retry storm is how an address gets blocked"


def test_any_other_failure_is_a_limitation_too(switched_on) -> None:
    result = instagram.collect(
        "luckycement", reader=_reader(raises=RuntimeError("boom")), sleeper=lambda s: None
    )
    assert not result.ok and "boom" in result.limitation


# -- pacing -------------------------------------------------------------------


def test_two_profiles_are_never_read_back_to_back(switched_on, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "instagram_pause_seconds", 30.0)
    ticks = iter([100.0, 100.0, 108.0, 138.0])
    slept = []
    read = _reader(_posts())

    instagram.collect("one", reader=read, clock=lambda: next(ticks), sleeper=slept.append)
    instagram.collect("two", reader=read, clock=lambda: next(ticks), sleeper=slept.append)

    assert slept == [22.0], "the second read waited out the rest of the pause"
    assert [call[0] for call in read.calls] == ["one", "two"]


def test_the_first_profile_of_a_pass_is_not_delayed(switched_on) -> None:
    slept = []
    instagram.collect("one", reader=_reader(_posts()), sleeper=slept.append)
    assert slept == []


def test_the_reader_is_given_the_configured_page_size_and_timeout(switched_on, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "instagram_max_posts", 7)
    monkeypatch.setattr(get_settings(), "instagram_timeout_seconds", 45.0)
    read = _reader(_posts())
    instagram.collect("one", reader=read, sleeper=lambda s: None)
    assert read.calls == [("one", 7, 45.0)]


# -- nothing about other people -----------------------------------------------


def test_no_collector_carries_a_commenter_or_an_author() -> None:
    """Stage 1, privacy by market: for a business in the EEA or the UK no
    personal data from social posts is stored. The surest way is that no
    post dataclass has a field for it, on any platform."""
    import dataclasses

    from app.social import browser

    forbidden = {"author", "commenter", "commenters", "comments_text", "username", "owner", "handle"}
    for post_type in (instagram.Post, browser.Post, youtube.Upload):
        names = {field.name for field in dataclasses.fields(post_type)}
        assert not (names & forbidden), (post_type.__name__, names & forbidden)


def test_mentions_are_scrubbed_from_a_caption_for_a_strict_region() -> None:
    from app import countries
    from app.social import collect

    assert countries.strict_personal_data("DE") and countries.strict_personal_data("GB")
    assert not countries.strict_personal_data("PK") and not countries.strict_personal_data(None)

    caption = "Thanks @imran.khan and @lahore_builders for the visit; email info@khaadi.com"
    scrubbed = collect.scrub_personal(caption)
    assert "@imran.khan" not in scrubbed and "@lahore_builders" not in scrubbed
    assert "[account]" in scrubbed and "for the visit" in scrubbed
    # An email address is not a mention; the text of the post is kept.
    assert "info@khaadi.com" in scrubbed
    assert collect.scrub_personal(None) is None and collect.scrub_personal("") == ""

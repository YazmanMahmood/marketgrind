"""Reading a LinkedIn company page in a browser, without the browser.

`browser.extract` is pure -- HTML in, posts out -- so the markup LinkedIn
served a guest on 9 December 2026 is reproduced here in miniature and the
reader is held to it. The browser itself is never started in the suite:
`collect` takes a fetch function, and these pass one that returns a string.

The rule that matters most is the first test: nothing is read unless the
operator switched the path on. The module exists because the user asked for
it and is off because the platform forbids it, and the setting is where
those two facts meet.
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.config import get_settings
from app.models.enums import SocialPlatform
from app.social import browser, platforms

NOW = dt.datetime(2026, 12, 9, 14, 30, tzinfo=dt.UTC)

ARTICLE = """
<article data-activity-urn="{urn}" data-id="main-feed-card">
  <div class="base-main-feed-card__entity-lockup">
    <a href="https://pk.linkedin.com/company/lucky-cement-limited">Lucky Cement Limited</a>
    <p class="text-color-text-low-emphasis"> 269,627 followers </p>
    <time class="flex-none"> {when} </time>
  </div>
  <p class="attributed-text-segment-list__content">{text}</p>
  <div data-id="social-actions__reactions"> {reactions} </div>
  <div data-id="social-actions__comments"> {comments} </div>
</article>
"""


def page(*articles: str) -> str:
    return "<html><body><main>" + "".join(articles) + "</main></body></html>"


def article(urn: str, when: str, text: str, reactions: str = "48", comments: str = "2 Comments") -> str:
    return ARTICLE.format(urn=urn, when=when, text=text, reactions=reactions, comments=comments)


@pytest.fixture
def switched_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "social_browser_collection", True)


@pytest.fixture
def switched_off(monkeypatch):
    monkeypatch.setattr(get_settings(), "social_browser_collection", False)


# -- the switch ---------------------------------------------------------------


def test_nothing_is_fetched_unless_the_operator_said_so(switched_off) -> None:
    calls = []

    def fetch(url, timeout):
        calls.append(url)
        return page(article("urn:li:activity:1", "1d", "Hello"))

    result = browser.collect("https://www.linkedin.com/company/x", fetch=fetch)

    assert calls == [], "the browser must not even be asked"
    assert not result.ok
    assert "SOCIAL_BROWSER_COLLECTION" in result.limitation


def test_linkedin_is_unreadable_until_switched_on(switched_off) -> None:
    linkedin = platforms.by_key(SocialPlatform.LINKEDIN)
    assert not platforms.readable(linkedin)
    assert "switched off" in platforms.limitation_for(linkedin)
    assert linkedin not in platforms.collectable()


def test_linkedin_becomes_readable_when_switched_on(switched_on) -> None:
    linkedin = platforms.by_key(SocialPlatform.LINKEDIN)
    assert platforms.readable(linkedin)
    assert platforms.limitation_for(linkedin) == ""
    assert linkedin in platforms.collectable()


def test_the_switch_does_not_make_the_walled_platforms_readable(switched_on) -> None:
    """A browser was tried against all four. Three showed nothing, and the
    flag records that: turning the switch on must not promise them."""
    for key in (SocialPlatform.FACEBOOK, SocialPlatform.X):
        platform = platforms.by_key(key)
        assert not platform.browser_readable
        assert not platforms.readable(platform)
        assert "browser does not help" in platforms.limitation_for(platform)
    # Instagram has its own switch and its own reader; the browser finding
    # lives in its setup note, beside what the guest reader does see.
    assert "browser does not help" in platforms.by_key(SocialPlatform.INSTAGRAM).setup


# -- reading the page ---------------------------------------------------------


def test_a_post_is_read_with_its_id_text_time_and_counts() -> None:
    posts = browser.extract(
        page(article("urn:li:activity:7535994356118425600", "1w", "Build with confidence.")),
        now=NOW,
    )

    assert len(posts) == 1
    post = posts[0]
    assert post.post_id == "urn:li:activity:7535994356118425600"
    assert post.text == "Build with confidence."
    assert post.url == "https://www.linkedin.com/feed/update/urn:li:activity:7535994356118425600/"
    assert post.like_count == 48
    assert post.comment_count == 2
    # A guest page has no view count, and null is not zero.
    assert post.view_count is None


def test_a_relative_time_becomes_a_day_not_an_instant() -> None:
    assert browser.when("1d", NOW) == dt.datetime(2026, 12, 8, tzinfo=dt.UTC)
    assert browser.when("2w", NOW) == dt.datetime(2026, 11, 25, tzinfo=dt.UTC)
    assert browser.when("1mo", NOW) == dt.datetime(2026, 11, 9, tzinfo=dt.UTC)
    # Hours keep the hour and drop the minutes, for the same reason: two
    # passes a minute apart must agree.
    assert browser.when("3h", NOW) == dt.datetime(2026, 12, 9, 11, tzinfo=dt.UTC)
    assert browser.when("yesterday", NOW) is None
    assert browser.when(None, NOW) is None


def test_a_card_without_an_activity_urn_is_not_a_post() -> None:
    """A 'people also viewed' card is an <article> too. Without the urn it
    cannot be linked to or de-duplicated, so it is not stored."""
    html = page(
        '<article data-id="suggested"><p class="attributed-text-segment-list__content">Follow us</p></article>',
        article("urn:li:activity:2", "1d", "Real"),
    )
    assert [post.text for post in browser.extract(html, now=NOW)] == ["Real"]


def test_the_same_post_twice_on_one_page_is_one_post() -> None:
    html = page(article("urn:li:activity:3", "1d", "Once"), article("urn:li:activity:3", "1d", "Once"))
    assert len(browser.extract(html, now=NOW)) == 1


def test_counts_absent_from_the_card_stay_null() -> None:
    html = page(
        '<article data-activity-urn="urn:li:activity:4"><p class="attributed-text-segment-list__content">Quiet</p></article>'
    )
    post = browser.extract(html, now=NOW)[0]
    assert post.like_count is None and post.comment_count is None
    assert post.published_at is None


# -- what collect says when it cannot read ------------------------------------


def test_a_sign_in_wall_is_reported_as_one(switched_on) -> None:
    result = browser.collect(
        "https://www.linkedin.com/company/x",
        fetch=lambda url, timeout: "<html><body>Sign in to view more content</body></html>",
    )
    assert not result.ok
    assert "sign-in wall" in result.limitation


def test_a_page_with_no_posts_is_not_a_wall(switched_on) -> None:
    result = browser.collect(
        "https://www.linkedin.com/company/x",
        fetch=lambda url, timeout: "<html><body><h1>Lucky Cement</h1></body></html>",
    )
    assert not result.ok
    assert "carried no posts" in result.limitation


def test_a_browser_failure_is_a_limitation_not_an_exception(switched_on) -> None:
    def fetch(url, timeout):
        raise TimeoutError("Page.goto: Timeout 60000ms exceeded")

    result = browser.collect("https://www.linkedin.com/company/x", fetch=fetch)
    assert not result.ok
    assert "could not load" in result.limitation
    assert "TimeoutError" in result.limitation


def test_posts_come_back_when_the_page_has_them(switched_on) -> None:
    result = browser.collect(
        "https://www.linkedin.com/company/x",
        fetch=lambda url, timeout: page(
            article("urn:li:activity:5", "1d", "First"),
            article("urn:li:activity:6", "3w", "Second"),
        ),
        now=NOW,
    )
    assert result.ok
    assert [post.text for post in result.posts] == ["First", "Second"]


# -- the shared store sees one shape ------------------------------------------


def test_a_browser_post_and_a_youtube_upload_present_the_same_surface() -> None:
    """`collect.store` reads post_id, title, description, published_at and
    the three counts off whatever it is given. Both kinds must answer."""
    from app.social.youtube import Upload

    post = browser.Post(post_id="urn:li:activity:7", text="Hi", published_at=None)
    upload = Upload(video_id="abc", title="T", description="D", published_at=None)
    for thing in (post, upload):
        for attribute in ("post_id", "title", "description", "published_at", "url",
                          "view_count", "like_count", "comment_count"):
            assert hasattr(thing, attribute), f"{type(thing).__name__} lacks {attribute}"
    assert upload.post_id == "abc"

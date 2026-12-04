"""Tests for URL normalisation, de-duplication keys and story grouping.

These are the functions that decide whether the same article gets collected
twice and whether nine reports of one event become one alert or nine. They are
pure functions with no database and no network, so they are cheap to test
thoroughly -- and worth testing thoroughly, because a bug here is invisible
until a user is annoyed by it.
"""

from __future__ import annotations

import pytest

from app.sources.normalize import (
    canonical_url,
    content_hash,
    looks_like_same_story,
    normalize_company,
    title_key,
    title_similarity,
    url_hash,
)


# -- canonical_url ----------------------------------------------------------


@pytest.mark.parametrize(
    "dirty, clean",
    [
        # Tracking parameters are noise.
        (
            "https://www.brecorder.com/news/40123456?utm_source=twitter&utm_medium=social",
            "https://www.brecorder.com/news/40123456",
        ),
        ("https://dawn.com/news/1234?fbclid=XYZ", "https://dawn.com/news/1234"),
        # Case in the host does not matter; case in the path does.
        ("https://WWW.DAWN.COM/News/1234", "https://www.dawn.com/News/1234"),
        # A fragment is a position on a page, not a different page.
        ("https://tribune.com.pk/story/99#comments", "https://tribune.com.pk/story/99"),
        # Trailing slash.
        ("https://propakistani.pk/2026/12/04/story/", "https://propakistani.pk/2026/12/04/story"),
        # Default ports carry no information.
        ("https://ogra.org.pk:443/notifications", "https://ogra.org.pk/notifications"),
        # Parameter order is not meaningful.
        ("https://x.pk/a?b=2&a=1", "https://x.pk/a?a=1&b=2"),
    ],
)
def test_canonical_url_strips_what_is_not_the_article(dirty: str, clean: str) -> None:
    assert canonical_url(dirty) == clean


def test_meaningful_query_parameters_survive() -> None:
    """Several Pakistani sites put the article id in the query string.

    Stripping the whole query string would collapse every article on those
    sites into a single URL -- so this is the case that must not regress.
    """
    url = "https://www.thenews.com.pk/print/article.php?id=98765"
    assert "id=98765" in canonical_url(url)


def test_the_same_article_hashes_the_same_however_it_arrives() -> None:
    plain = "https://www.brecorder.com/news/40123456"
    shared = "https://www.brecorder.com/news/40123456/?utm_source=whatsapp#top"
    assert url_hash(plain) == url_hash(shared)


def test_different_articles_do_not_collide() -> None:
    assert url_hash("https://dawn.com/news/1") != url_hash("https://dawn.com/news/2")


# -- content_hash -----------------------------------------------------------


def test_reformatted_text_is_still_the_same_text() -> None:
    body = (
        "The State Bank of Pakistan kept the policy rate unchanged at 11 percent "
        "on Monday, citing a continued decline in headline inflation and an "
        "improving external account position for the current fiscal year."
    )
    assert content_hash(body) == content_hash(f"  {body.upper()}  \n\n")


def test_short_text_has_no_content_hash() -> None:
    """A failed extraction yields a few characters. If those hashed, every
    failure would look like a duplicate of every other failure."""
    assert content_hash("Page not found") is None
    assert content_hash("") is None


# -- title_key and story grouping -------------------------------------------


def test_the_same_event_reported_two_ways_shares_a_key() -> None:
    a = "SBP raises policy rate to 22%"
    b = "Policy rate raised to 22% by SBP"
    assert title_key(a) == title_key(b)


def test_nine_outlets_one_story() -> None:
    headlines = [
        "OGRA raises petrol price by Rs9.5 per litre",
        "Petrol price raised by Rs9.5 per litre: OGRA",
        "OGRA announces Rs9.5 increase in petrol price per litre",
    ]
    for other in headlines[1:]:
        assert looks_like_same_story(headlines[0], other), other


def test_different_events_stay_apart() -> None:
    """Wrongly merging two events is worse than two alerts: the merged one
    hides the other completely."""
    assert not looks_like_same_story(
        "OGRA raises petrol price by Rs9.5 per litre",
        "SBP keeps policy rate unchanged at 11 percent",
    )
    assert not looks_like_same_story(
        "Cement prices rise in Punjab",
        "Sugar prices fall in Sindh",
    )


def test_similarity_is_bounded() -> None:
    assert title_similarity("", "anything") == 0.0
    assert title_similarity("same words here", "same words here") == 1.0


# -- company names ----------------------------------------------------------


@pytest.mark.parametrize(
    "written, normalized",
    [
        ("Lucky Cement Limited", "lucky cement"),
        ("LUCKY CEMENT LTD.", "lucky cement"),
        ("Lucky Cement", "lucky cement"),
        ("Engro Corporation Ltd", "engro"),
        ("Millat Tractors Limited", "millat tractors"),
    ],
)
def test_company_suffixes_do_not_decide_whether_an_alert_fires(
    written: str, normalized: str
) -> None:
    assert normalize_company(written) == normalized


def test_a_name_made_only_of_suffixes_is_not_emptied() -> None:
    """"Pakistan Industries" must not normalise down to nothing, or it would
    match every article mentioning anything."""
    assert normalize_company("Pakistan Industries") != ""


def test_blank_input_is_handled_everywhere() -> None:
    assert canonical_url("") == ""
    assert title_key("") == ""
    assert normalize_company("") == ""

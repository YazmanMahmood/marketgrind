"""Tests for the design system.

The important one is `test_every_token_is_in_the_stylesheet`. Colours live in
two places by necessity -- Python, because the Phase 6 alert emails must have
them written inline, and CSS, because the web pages need custom properties --
and two copies of anything drift. These tests make the drift a test failure
rather than a Tuesday morning where the emails are subtly the wrong green.
"""

from __future__ import annotations

import re
import warnings
from pathlib import Path

import pytest

from app.design.tokens import (
    COLOURS,
    DARK_COLOURS,
    email_colour,
    tone_for_direction,
    tone_for_sentiment,
    tone_for_urgency,
)

CSS_PATH = Path(__file__).resolve().parents[1] / "app" / "static" / "css" / "marketgrind.css"
CSS = CSS_PATH.read_text(encoding="utf-8")

#: `:root { ... }` — the light palette.
_LIGHT_BLOCK = re.compile(r":root\s*\{(.*?)\n\}", re.DOTALL)
#: `:root[data-theme="dark"] { ... }` — the explicit dark choice.
_DARK_BLOCK = re.compile(r':root\[data-theme="dark"\]\s*\{(.*?)\n\}', re.DOTALL)
#: The media-query block, which must match the explicit one exactly.
_MEDIA_BLOCK = re.compile(r':root:not\(\[data-theme="light"\]\)\s*\{(.*?)\n  \}', re.DOTALL)

_DECLARATION = re.compile(r"--c-([a-z-]+):\s*([^;]+);")


def _tokens_in(block: str) -> dict[str, str]:
    return {name: value.strip() for name, value in _DECLARATION.findall(block)}


@pytest.fixture(scope="module")
def light_block() -> dict[str, str]:
    match = _LIGHT_BLOCK.search(CSS)
    assert match, "could not find the :root block in marketgrind.css"
    return _tokens_in(match.group(1))


@pytest.fixture(scope="module")
def dark_block() -> dict[str, str]:
    match = _DARK_BLOCK.search(CSS)
    assert match, 'could not find the :root[data-theme="dark"] block'
    return _tokens_in(match.group(1))


# -- the two sources of truth agree ------------------------------------------


def test_every_token_is_in_the_stylesheet(light_block: dict[str, str]) -> None:
    for name, value in COLOURS.items():
        assert name in light_block, f"--c-{name} is in tokens.py but not in the stylesheet"
        assert light_block[name] == value, (
            f"--c-{name} is {light_block[name]} in CSS and {value} in tokens.py"
        )


def test_every_dark_token_is_in_the_stylesheet(dark_block: dict[str, str]) -> None:
    for name, value in DARK_COLOURS.items():
        assert name in dark_block, f"--c-{name} is missing from the dark block"
        assert dark_block[name] == value, (
            f"--c-{name} is {dark_block[name]} in CSS and {value} in tokens.py"
        )


def test_the_stylesheet_has_no_colour_tokens_python_does_not_know_about(
    light_block: dict[str, str],
) -> None:
    """Otherwise an email cannot use a colour the website has."""
    extra = set(light_block) - set(COLOURS)
    assert not extra, f"in the stylesheet but not in tokens.py: {sorted(extra)}"


def test_light_and_dark_define_the_same_tokens() -> None:
    """A token defined in one palette and not the other means a component
    that loses its colour when the theme changes."""
    assert set(COLOURS) == set(DARK_COLOURS)


def test_the_media_query_and_the_explicit_dark_block_match(dark_block: dict[str, str]) -> None:
    """Dark mode is applied two ways -- the system preference, and an explicit
    choice. If the two blocks disagree, a reader who presses the toggle gets a
    different page from one whose phone is in night mode."""
    match = _MEDIA_BLOCK.search(CSS)
    assert match, "could not find the prefers-color-scheme block"
    assert _tokens_in(match.group(1)) == dark_block


def test_the_system_preference_can_be_overridden_by_choosing_light() -> None:
    """The guard that lets "light" beat a dark operating system. Without
    `:not([data-theme="light"])` the toggle only works one way."""
    assert ':root:not([data-theme="light"])' in CSS


# -- the stylesheet uses only tokens it has ----------------------------------


def test_every_colour_the_stylesheet_uses_is_defined() -> None:
    """Catches a typo like var(--c-danger-txt), which fails silently in a
    browser: the property is simply unset and the element inherits."""
    used = set(re.findall(r"var\(--c-([a-z-]+)\)", CSS))
    undefined = used - set(COLOURS)
    assert not undefined, f"used in CSS but never defined: {sorted(undefined)}"


def test_colours_outside_the_token_blocks_are_only_the_ones_we_allow() -> None:
    """Nothing should hard-code a colour where a token would do.

    The print block is the exception and is allowed: a printed page is black
    on white paper whatever the reader's theme is, and the favicon's palette
    is in the SVG rather than here.
    """
    body = CSS
    for pattern in (_LIGHT_BLOCK, _DARK_BLOCK, _MEDIA_BLOCK):
        body = pattern.sub("", body)
    body = body.split("@media print")[0]

    stray = re.findall(r"#[0-9a-fA-F]{3,8}\b", body)
    assert not stray, f"hard-coded colours outside the token blocks: {stray}"


# -- tone mappings -----------------------------------------------------------


def test_high_urgency_is_danger_not_celebration() -> None:
    assert tone_for_urgency("high") == "danger"
    assert tone_for_urgency("medium") == "warning"
    assert tone_for_urgency("low") == "plain"


def test_a_price_rise_reads_as_bad_news() -> None:
    """The opposite of a stock chart, and deliberately so: the reader is
    watching their costs, not their portfolio."""
    assert tone_for_direction("up") == "danger"
    assert tone_for_direction("down") == "success"
    assert tone_for_direction("unchanged") == "plain"


def test_sentiment_reads_the_ordinary_way_round() -> None:
    """Sentiment is about the news, not about costs, so positive is green."""
    assert tone_for_sentiment("positive") == "success"
    assert tone_for_sentiment("negative") == "danger"


def test_an_unknown_value_falls_back_to_plain_rather_than_raising() -> None:
    for value in (None, "", "sideways", "HIGH "):
        assert tone_for_urgency(value) in {"plain", "danger"}
    assert tone_for_direction("sideways") == "plain"


def test_an_email_can_read_a_colour() -> None:
    assert email_colour("brand") == COLOURS["brand"]
    assert email_colour("danger").startswith("#")


def test_an_email_asking_for_a_colour_that_does_not_exist_is_told_where_to_add_it() -> None:
    with pytest.raises(KeyError, match="COLOURS"):
        email_colour("puce")


# -- the stylesheet's own properties -----------------------------------------


def test_the_focus_style_is_never_removed() -> None:
    """outline: none without a replacement is how a page becomes unusable
    with a keyboard."""
    assert "outline: 2px solid var(--c-focus)" in CSS
    assert "outline: none" not in CSS


def test_reduced_motion_is_honoured() -> None:
    assert "prefers-reduced-motion: reduce" in CSS


def test_buttons_are_thumb_sized() -> None:
    """Most of this is read on a phone, so a 44px target is the floor."""
    assert "min-height: 2.75rem" in CSS


def test_the_page_has_a_gutter_at_phone_width() -> None:
    assert "padding-inline: var(--s-4)" in CSS


def test_layout_uses_logical_properties_so_urdu_works() -> None:
    """Right-to-left is nearly free if the stylesheet never says left or
    right. These are the properties that make that true."""
    for prop in ("padding-inline", "inset-inline-start", "border-inline-start", "margin-inline"):
        assert prop in CSS, f"{prop} not used; RTL will need manual overrides"


def test_no_fixed_pixel_font_sizes() -> None:
    """A reader who has made their browser text bigger has done it for a
    reason, and px font sizes ignore them."""
    assert not re.search(r"font-size:\s*\d+px", CSS)


def test_the_stylesheet_is_small_enough_to_ship_uncompressed() -> None:
    """The whole argument for hand-writing this rather than using the Tailwind
    CDN is page weight on a Pakistani mobile connection. If it ever grows past
    a CDN-sized payload, that argument is gone."""
    assert CSS_PATH.stat().st_size < 40_000, "the stylesheet has grown too large"


# -- the pages -------------------------------------------------------------


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return TestClient(app, follow_redirects=False)


def test_the_style_guide_renders_every_component(client) -> None:
    response = client.get("/style-guide")
    assert response.status_code == 200
    html = response.text

    for component in ("btn--primary", "badge--danger", "alert-card", "stat__value",
                      "notice--warning", "empty__title", "figure-row", "table"):
        assert component in html, f"{component} is missing from the style guide"


def test_the_style_guide_shows_both_palettes(client) -> None:
    html = client.get("/style-guide").text
    assert COLOURS["brand"] in html
    assert DARK_COLOURS["brand"] in html


def test_the_style_guide_shows_urdu_right_to_left(client) -> None:
    html = client.get("/style-guide").text
    assert 'lang="ur" dir="rtl"' in html
    assert "حکومت" in html


def test_the_evidence_sentence_appears_with_every_figure(client) -> None:
    """The reader's proof that we read a number rather than produced it."""
    html = client.get("/style-guide").text
    assert "The government has increased the price of petrol" in html
    assert "read the number out of the article rather than produced it" in html


def test_the_base_layout_is_navigable_by_keyboard(client) -> None:
    html = client.get("/style-guide").text
    assert 'class="skip-link" href="#main"' in html
    assert 'id="main"' in html


def test_the_base_layout_declares_language_direction_and_theme(client) -> None:
    html = client.get("/style-guide").text
    assert '<html lang="en" dir="ltr">' in html
    assert 'name="color-scheme" content="light dark"' in html
    assert 'name="viewport"' in html


def test_the_stylesheet_url_is_cache_busted(client) -> None:
    """The file is served with a long cache lifetime, so a deploy has to
    change its URL or readers keep the old one."""
    from app.web.templates import ASSET_VERSION

    assert f"marketgrind.css?v={ASSET_VERSION}" in client.get("/style-guide").text
    assert ASSET_VERSION != "dev", "the stylesheet was not found at import time"


def test_the_theme_toggle_survives_blocked_storage(client) -> None:
    """localStorage throws in a private window with site data blocked, and a
    theme preference is not worth a blank page. The script is a static file
    now (the content-security policy refuses inline scripts), so the page is
    checked for loading it and the file for guarding every storage call."""
    html = client.get("/style-guide").text
    assert "/static/js/theme.js" in html
    script = client.get("/static/js/theme.js").text
    assert script.count("try {") >= 2 and "catch (e)" in script


def test_the_style_guide_is_not_served_in_production() -> None:
    """It is a development tool. In production it would only be a surface."""
    import app.main as main_module

    assert 'settings.environment != "production"' in Path(
        main_module.__file__
    ).read_text(encoding="utf-8")

"""What the hardening pass promised: throttles, the address guard, a bounded
body, literal search terms and the headers every response carries."""

from __future__ import annotations

import pytest

from app import ratelimit
from app.sources import http
from app.sources.normalize import escape_like
from tests.test_sources import FakeHttp, _stubbed


# -- counting attempts --------------------------------------------------------


def test_a_window_refuses_the_hit_past_its_limit_and_forgets_on_clear() -> None:
    window = ratelimit.SlidingWindow(limit=3, window_seconds=60)
    assert [window.allow("k") for _ in range(4)] == [True, True, True, False]
    assert window.remaining("k") == 0
    window.clear("k")
    assert window.allow("k")


def test_keys_do_not_count_against_each_other() -> None:
    window = ratelimit.SlidingWindow(limit=1, window_seconds=60)
    assert window.allow("a") and window.allow("b")
    assert not window.allow("a")


def test_the_table_sweeps_itself_rather_than_growing_for_ever(monkeypatch) -> None:
    import time

    monkeypatch.setattr(ratelimit, "SWEEP_AT", 5)
    window = ratelimit.SlidingWindow(limit=2, window_seconds=0.001)
    for index in range(20):
        window.allow(f"k{index}")
    # Once every key is stale, the next hit sweeps them all away.
    time.sleep(0.02)
    window.allow("fresh")
    assert set(window._hits) == {"fresh"}


# -- where the client will go -------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/",
        "http://localhost/",
        "http://api.localhost/",
        "http://127.0.0.1/",
        "http://10.0.0.5/",
        "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/",
        "http://0.0.0.0/",
        "http://",
    ],
)
def test_internal_addresses_are_refused_without_a_lookup(url: str) -> None:
    assert http.literal_host_problem(url) is not None


def test_a_public_name_passes_the_literal_check_and_a_public_ip_too() -> None:
    assert http.literal_host_problem("https://www.dawn.com/feed") is None
    assert http.literal_host_problem("http://8.8.8.8/") is None


def test_the_client_refuses_rather_than_fetches_an_internal_address() -> None:
    fake = FakeHttp(forbid=True)
    client = _stubbed(fake, respect_robots=False)
    result = client.get("http://10.0.0.5/admin", check_robots=False)
    assert not result.ok
    assert result.error and result.error.startswith("refused")
    assert fake.asked == []


def test_a_redirect_to_an_internal_address_is_refused_at_that_hop() -> None:
    http.reset()
    fake = FakeHttp(redirects={"https://x.example/go": "http://169.254.169.254/"})
    client = _stubbed(fake, respect_robots=False, per_domain_delay=0)
    result = client.get("https://x.example/go", check_robots=False, max_retries=0)
    assert not result.ok
    assert "private address" in (result.error or "")
    assert fake.asked == ["https://x.example/go"]


def test_a_redirect_to_a_public_page_is_followed() -> None:
    http.reset()
    fake = FakeHttp(
        pages={"https://x.example/there": "hello"},
        redirects={"https://x.example/here": "https://x.example/there"},
    )
    client = _stubbed(fake, respect_robots=False, per_domain_delay=0)
    result = client.get("https://x.example/here", check_robots=False, max_retries=0)
    assert result.ok and result.text == "hello"
    assert result.url == "https://x.example/there"


def test_a_body_past_the_cap_is_dropped_not_held() -> None:
    http.reset()
    fake = FakeHttp(pages={"https://x.example/big": "x" * 5000})
    client = _stubbed(fake, respect_robots=False, per_domain_delay=0, max_body_bytes=4096)
    result = client.get("https://x.example/big", check_robots=False, max_retries=0)
    assert not result.ok
    assert result.content is None
    assert "too large" in (result.error or "")


# -- search terms -------------------------------------------------------------


def test_a_search_term_is_literal_in_a_like_pattern() -> None:
    assert escape_like("100%") == "100\\%"
    assert escape_like("a_b") == "a\\_b"
    assert escape_like("back\\slash") == "back\\\\slash"


# -- headers ------------------------------------------------------------------


def test_every_response_carries_the_protective_headers() -> None:
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as client:
        response = client.get("/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"


def test_scripts_come_from_this_origin_only() -> None:
    """No inline script, no eval, no other host.

    The admin portal used to load Tailwind's play build from a CDN and
    compile its stylesheet in the browser, which needed 'unsafe-eval' and
    two third-party hosts in the policy. The stylesheet is compiled ahead
    of time now and the theme script is a file under /static, so the policy
    can say what it should have said from the start. This test keeps it so:
    a template that brings a CDN back fails here before it ships.
    """
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as client:
        policy = client.get("/health").headers["content-security-policy"]
    directives = {
        parts[0]: parts[1:] for parts in (d.split() for d in policy.split(";")) if parts
    }
    assert directives["script-src"] == ["'self'"]
    assert "'unsafe-eval'" not in policy
    assert not [source for source in directives["style-src"] if source.startswith("http")]


def test_no_template_loads_anything_from_another_host() -> None:
    """The policy above would block it silently; this says so out loud."""
    import re
    from pathlib import Path

    templates = Path(__file__).resolve().parents[1] / "app" / "templates"
    offending = []
    for path in templates.rglob("*.html"):
        if path.parent.name == "email":
            continue  # mail clients have no policy; those templates inline everything
        text = path.read_text(encoding="utf-8")
        if re.search(r"""<(script|link)[^>]+(src|href)=["']https?://""", text):
            offending.append(f"{path.relative_to(templates)} loads from another host")
        if re.search(r"<script(?![^>]*\bsrc=)[^>]*>", text):
            offending.append(f"{path.relative_to(templates)} has an inline script")
        if re.search(r"""\son[a-z]+=["']""", text):
            offending.append(f"{path.relative_to(templates)} has an inline handler")
    assert offending == []


def test_a_malformed_url_is_refused_rather_than_raised() -> None:
    assert http.literal_host_problem("http://[::1") == "bad url"
    fake = FakeHttp(forbid=True)
    client = _stubbed(fake, respect_robots=False)
    result = client.get("http://[::1", check_robots=False)
    assert not result.ok and "bad url" in (result.error or "")


def test_a_path_of_our_own_survives_the_link_check() -> None:
    from app.api.v1.serialise import _link, _site_link

    assert _site_link("/feed/42") == "/feed/42"
    assert _site_link("//evil.example/x") == ""
    assert _site_link("https://dawn.com/x") == "https://dawn.com/x"
    assert _link("javascript:alert(1)") == ""

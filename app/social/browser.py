"""Reading a company's public LinkedIn page in a real browser.

Everything else in this project fetches as itself: a named User-Agent, a
contact address, robots.txt obeyed. This module is the one exception, and
it is an exception the operator has to switch on. It drives a headless
Chromium through scrapling's stealth fetcher, which presents itself as an
ordinary browser and does not consult robots.txt, and LinkedIn's terms
forbid what it does. `SOCIAL_BROWSER_COLLECTION` is off by default so that
nobody runs it without having read this paragraph.

**Why LinkedIn and only LinkedIn.** Each platform's public page was rendered
in exactly this browser on 9 December 2026, for a real Pakistani company:

    Facebook    a sign-in wall; "This content isn't available at the moment"
    Instagram   the header and follower / post counts; no posts
    X           the profile header and "0 posts"
    LinkedIn    the ten most recent posts, each in an <article> carrying
                the post's own urn, its text, a relative time and its
                reaction and comment counts

So a browser reaches LinkedIn and nothing else, and the other three are
recorded as such in `platforms.py` rather than attempted on every pass.

**What a post is here.** `data-activity-urn` on the article is LinkedIn's
own id for the post and is stable, which is what makes a nightly pass
idempotent and gives a permalink. The text is their wording. The time is
relative -- "1d", "2w" -- so `published_at` is a day-level approximation and
is marked as one on the field that carries it, never as an instant somebody
could cite.

**What it does not do.** No scrolling, no "see more", no sign-in, ever. A
guest sees a page of recent posts and that is what is read.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import Callable

from app.config import get_settings
from app.logging import get_logger

log = get_logger("social")

#: The permalink LinkedIn serves for an activity urn.
PERMALINK = "https://www.linkedin.com/feed/update/{urn}/"

#: "1d", "3w", "2mo", "1yr". Hours too, for a post from this morning.
RELATIVE = re.compile(r"^\s*(\d+)\s*(h|d|w|mo|yr|y)\s*$")

#: The whole-page text that means a guest was turned away. Checked only when
#: no article was found: a page of posts also carries a "Sign in" link.
WALL = re.compile(r"sign in to view|join now to see|this content isn't available", re.I)


@dataclass
class Post:
    """One post, as the guest page showed it."""

    #: LinkedIn's own id, e.g. "urn:li:activity:7535994356118425600".
    post_id: str
    text: str
    #: Approximate. Derived from a relative label such as "1w", so it is
    #: right to within the unit of that label and no closer. Null when the
    #: label could not be read.
    published_at: dt.datetime | None
    like_count: int | None = None
    comment_count: int | None = None

    #: A guest page carries no view count. Null, never zero.
    view_count: None = None

    @property
    def url(self) -> str:
        return PERMALINK.format(urn=self.post_id)

    # The shared store in `collect.py` was written for YouTube uploads and
    # reads a title and a description. A post has no title; its text is the
    # body.
    @property
    def title(self) -> None:
        return None

    @property
    def description(self) -> str:
        return self.text


@dataclass
class Collected:
    """The result of one pass over one page."""

    posts: list[Post] = field(default_factory=list)
    #: Why nothing came back, when nothing did. Empty on success.
    limitation: str = ""

    @property
    def ok(self) -> bool:
        return not self.limitation


def when(label: str | None, now: dt.datetime | None = None) -> dt.datetime | None:
    """Turn "2w" into a moment, to the precision the label has.

    The result is truncated to the unit: a post marked "1w" is placed a week
    ago at midnight, not at the second this ran, so two passes a minute
    apart agree about it.
    """
    if not label:
        return None
    match = RELATIVE.match(label)
    if match is None:
        return None
    amount, unit = int(match.group(1)), match.group(2)
    now = now or dt.datetime.now(dt.UTC)
    if unit == "h":
        return (now - dt.timedelta(hours=amount)).replace(minute=0, second=0, microsecond=0)
    days = {"d": 1, "w": 7, "mo": 30, "yr": 365, "y": 365}[unit] * amount
    return (now - dt.timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)


def _count(text: str | None) -> int | None:
    """The leading figure in "2 Comments" or " 48 ", or None."""
    if not text:
        return None
    match = re.search(r"\d[\d,]*", text)
    if match is None:
        return None
    return int(match.group(0).replace(",", ""))


def _squash(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def extract(html: str, now: dt.datetime | None = None) -> list[Post]:
    """Every post on a rendered page, in page order.

    Pure: HTML in, posts out, so it can be tested against a saved page
    without a browser. An article without an activity urn is skipped -- it
    is a card about something else, and a post we cannot identify is a post
    we cannot de-duplicate or link to.
    """
    from scrapling import Selector

    page = Selector(html)
    posts: list[Post] = []
    seen: set[str] = set()
    for article in page.css("article"):
        urn = (article.attrib.get("data-activity-urn") or "").strip()
        if not urn.startswith("urn:li:activity:") or urn in seen:
            continue
        seen.add(urn)

        body = article.css("p.attributed-text-segment-list__content")
        text = _squash(" ".join(part.get_all_text() for part in body)) if body else ""
        if not text:
            continue

        times = article.css("time")
        label = _squash(times[0].get_all_text()) if times else None
        reactions = article.css('[data-id="social-actions__reactions"]')
        comments = article.css('[data-id="social-actions__comments"]')

        posts.append(
            Post(
                post_id=urn,
                text=text,
                published_at=when(label, now),
                like_count=_count(reactions[0].get_all_text()) if reactions else None,
                comment_count=_count(comments[0].get_all_text()) if comments else None,
            )
        )
    return posts


def looks_like_a_wall(html: str) -> bool:
    return bool(WALL.search(html))


Fetch = Callable[[str, float], str]


def _fetch(url: str, timeout: float) -> str:
    """Render the page in a headless Chromium and return its HTML.

    Imported here rather than at module level: scrapling's browser side
    pulls in Playwright, and nothing else in the process should pay for
    that unless this path is actually taken.
    """
    from scrapling.fetchers import StealthyFetcher

    page = StealthyFetcher.fetch(
        url, headless=True, network_idle=True, timeout=int(timeout * 1000)
    )
    return page.html_content


def collect(url: str, fetch: Fetch | None = None, now: dt.datetime | None = None) -> Collected:
    """Read one company page. Never raises; the limitation says what happened."""
    settings = get_settings()
    if not settings.social_browser_collection:
        return Collected(
            limitation=(
                "Browser collection is switched off. Set "
                "SOCIAL_BROWSER_COLLECTION=true to read public LinkedIn pages "
                "in a headless browser -- see .env.example for what that means."
            )
        )

    fetch = fetch or _fetch
    try:
        html = fetch(url, settings.browser_timeout_seconds)
    except Exception as exc:  # noqa: BLE001 -- a browser fails in many ways, all of them "could not load"
        log.warning(
            "browser fetch failed",
            extra={"url": url, "detail": f"{type(exc).__name__}: {exc}"[:200]},
        )
        return Collected(limitation=f"The browser could not load the page ({type(exc).__name__}).")

    posts = extract(html, now)
    if posts:
        return Collected(posts=posts)
    if looks_like_a_wall(html):
        return Collected(
            limitation="LinkedIn showed a sign-in wall instead of the page, so nothing was read."
        )
    return Collected(
        limitation=(
            "The page rendered but carried no posts. A guest sees only a "
            "company's most recent posts, and some pages show none at all."
        )
    )

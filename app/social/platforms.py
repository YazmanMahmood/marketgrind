"""The five platforms, and what may lawfully be done with each.

The brief names Facebook, Instagram, LinkedIn, X and YouTube. This table says
what each one's public page URLs look like, how to read a handle out of one,
and -- the field that matters most -- what collection method is actually
available for it.

**Why `collection` is in this table rather than discovered later.** §5 is
explicit: do not assume every platform permits automated scraping, and where
a platform offers no lawful method, report the limitation rather than working
around it. A limitation that lives in somebody's head gets forgotten the
first time a feature is urgent. Writing it beside the platform means the
collection work cannot be built without reading it, and the interface can
tell a reader *why* a page they can open in a browser has nothing behind it
here.

Nothing in this module touches a platform. It parses URLs, and that is all.
Discovery reads a company's own website; see `discovery.py` for why that is
the only source of truth this engine trusts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from app.models.enums import SocialPlatform

#: Path segments that are a platform's own furniture rather than anybody's
#: account. A link to facebook.com/sharer or linkedin.com/shareArticle is a
#: share button on the page we are reading, not an account the company owns.
RESERVED = frozenset(
    {
        "", "sharer", "share", "sharearticle", "share-offsite",
        "home", "login", "signup", "register", "help", "about", "privacy",
        "terms", "policies", "legal", "settings", "search", "explore",
        "intent", "hashtag", "watch", "results", "feed", "pages", "profile.php",
        "plugins", "dialog", "tr", "embed", "widgets", "oauth", "sorry",
    }
)


@dataclass(frozen=True)
class Platform:
    """One platform: how to recognise its pages, and what we may collect."""

    key: SocialPlatform
    label: str
    #: Hostnames that belong to this platform, without "www.".
    hosts: tuple[str, ...]
    #: Reads the account name out of a URL path. The first capturing group is
    #: the handle. Anchored, because a loose pattern turns a share link into
    #: an account.
    path: re.Pattern[str]
    #: What is lawfully available for collection, in words a reader can
    #: understand. Empty means a method exists; a string means it does not,
    #: and says why. §5: report the limitation rather than bypassing it.
    collection: str
    #: What it costs to turn that method on, when the answer is not simply
    #: "an API key". Free everywhere it is set -- an account to create, a
    #: review to pass -- but not nothing, and a reader deciding where to
    #: spend an afternoon should see it.
    setup: str = ""
    #: Whether the platform's public page, rendered in a headless browser,
    #: carries posts a guest can read. Established by rendering each one on
    #: 9 December 2026 (see app/social/browser.py); true for LinkedIn alone.
    #: Only consulted when the operator has switched browser collection on,
    #: because what is *reachable* and what is *lawful* are different
    #: questions and this flag answers only the first.
    browser_readable: bool = False
    #: The settings attribute that, when true, lets this platform be read
    #: although `collection` says it may not be: the operator's written
    #: decision to go past the platform's terms. Empty means no such switch.
    switch: str = ""

    @property
    def available(self) -> bool:
        """Whether anything can lawfully be read from this platform."""
        return not self.collection

    def handle_of(self, url: str) -> str | None:
        """The account name in this URL, or None if it is not an account."""
        match = self.path.match(_path_of(url))
        if match is None:
            return None
        handle = match.group(1).strip("/").strip()
        if not handle or handle.lower() in RESERVED:
            return None
        return handle


def limitation_for(platform: Platform) -> str:
    """Why this platform cannot be read right now, or "" if it can.

    The lawful method first. Failing that, the platform's operator switch --
    the browser path for LinkedIn, the guest reader for Instagram -- but only
    if it is on in settings, which is the one place that decision is made.
    The sentence a reader sees therefore changes when the setting does,
    without any other file knowing the setting exists.
    """
    if platform.available:
        return ""
    if platform.switch:
        from app.config import get_settings

        if getattr(get_settings(), platform.switch):
            return ""
    return platform.collection


def readable(platform: Platform) -> bool:
    return not limitation_for(platform)


PLATFORMS: tuple[Platform, ...] = (
    Platform(
        key=SocialPlatform.FACEBOOK,
        label="Facebook",
        hosts=("facebook.com", "fb.com", "m.facebook.com", "web.facebook.com"),
        # Pages live at /name and /pages/Name/id. profile.php?id= is
        # deliberately not matched: it carries no readable handle, and a
        # numeric id we cannot attribute to anyone is worse than no row.
        path=re.compile(r"^/(?:pages/[^/]+/)?([A-Za-z0-9._-]{2,})/?$"),
        collection=(
            "Reading another company's Page needs Meta's Page Public Content "
            "Access, which is granted only after an App Review that is "
            "stricter than most. Until that is passed, nothing is collected. "
            "A browser does not help: the public Page shows a sign-in wall "
            "and no posts (checked 9 December 2026)."
        ),
        setup=(
            "Meta App Review for Page Public Content Access: free, but it "
            "asks for a detailed account of what the data is for and is "
            "refused more often than it is granted."
        ),
    ),
    Platform(
        key=SocialPlatform.INSTAGRAM,
        label="Instagram",
        hosts=("instagram.com",),
        path=re.compile(r"^/([A-Za-z0-9._]{2,30})/?$"),
        # The sanctioned route is Business Discovery: free, but it needs an
        # Instagram Business account of our own and a Meta app, and reaches
        # only Business or Creator accounts. It is not built. What is built
        # is app/social/instagram.py, which reads a public profile as a
        # guest through instaloader -- against the terms, and switched on by
        # INSTAGRAM_COLLECTION as the user's interim decision of 18 December
        # 2026, until the Gemini search path has a paid tier behind it.
        collection=(
            "Instagram's terms forbid automated collection, and its own route "
            "(Business Discovery) needs a Business account and a Meta app that "
            "nobody has set up. A guest reader is built but switched off "
            "(INSTAGRAM_COLLECTION). Turning it on is the operator's decision, "
            "not the product's."
        ),
        setup=(
            "The sanctioned route needs an Instagram Business account and a "
            "Facebook app, both free, and only reaches accounts that are "
            "themselves Business or Creator accounts. A browser does not help: "
            "the public profile shows follower and post counts and no posts "
            "(checked 9 December 2026); instaloader reads the same page's data "
            "endpoints as a guest, throttled, and sees a public account's "
            "recent posts (checked 18 December 2026)."
        ),
        switch="instagram_collection",
    ),
    Platform(
        key=SocialPlatform.LINKEDIN,
        label="LinkedIn",
        hosts=("linkedin.com",),
        path=re.compile(r"^/(?:company|showcase|school)/([A-Za-z0-9._-]{2,})/?$"),
        collection=(
            "LinkedIn's terms forbid automated collection, and its APIs are "
            "limited to pages you administer. Its public company pages do "
            "show a browser the most recent posts, and a browser-based reader "
            "is built but switched off (SOCIAL_BROWSER_COLLECTION). Turning "
            "it on is the operator's decision, not the product's."
        ),
        browser_readable=True,
        switch="social_browser_collection",
    ),
    Platform(
        key=SocialPlatform.X,
        label="X",
        hosts=("x.com", "twitter.com", "mobile.twitter.com"),
        path=re.compile(r"^/([A-Za-z0-9_]{1,15})/?$"),
        collection=(
            "X charges per read -- pay-as-you-go since February 2026, with "
            "no free tier. Nothing is collected until somebody decides a "
            "competitor's post is worth the fraction of a cent it costs. A "
            "browser does not help: the public profile shows the header and "
            "\"0 posts\" without signing in (checked 9 December 2026)."
        ),
    ),
    Platform(
        key=SocialPlatform.YOUTUBE,
        label="YouTube",
        hosts=("youtube.com", "m.youtube.com", "youtu.be"),
        path=re.compile(r"^/(?:@|c/|channel/|user/)([A-Za-z0-9._-]{2,})/?$"),
        # The one that is genuinely open, which is why it is worth naming.
        # The Data API serves another channel's public uploads under an API
        # key, within a published quota.
        collection="",
    ),
)

_BY_KEY = {platform.key: platform for platform in PLATFORMS}
_BY_HOST = {host: platform for platform in PLATFORMS for host in platform.hosts}


def _host_of(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _path_of(url: str) -> str:
    return urlsplit(url).path or "/"


def by_key(key: SocialPlatform) -> Platform:
    return _BY_KEY[key]


def for_url(url: str) -> Platform | None:
    """Which platform this URL belongs to, if any."""
    return _BY_HOST.get(_host_of(url))


def collectable() -> tuple[Platform, ...]:
    """The platforms something can be read from, as configured right now.

    YouTube always; LinkedIn when the operator has switched the browser
    path on. The interface uses this to explain why a page we have verified
    still has nothing behind it, which is a better answer than an empty
    panel and an unexplained silence.
    """
    return tuple(platform for platform in PLATFORMS if readable(platform))


def parse(url: str) -> tuple[Platform, str] | None:
    """A platform and a handle, or None if this is not an account page.

    The filter that does most of the work. A company's homepage is full of
    links to platforms that are not accounts -- share buttons, a tracking
    pixel, an embedded video -- and every one of them would otherwise become
    a social profile we claimed to have verified.
    """
    platform = for_url(url)
    if platform is None:
        return None
    handle = platform.handle_of(url)
    if handle is None:
        return None
    return platform, handle


def canonical_url(platform: Platform, handle: str) -> str:
    """One spelling per account, so a page found twice is one row."""
    host = platform.hosts[0]
    if platform.key is SocialPlatform.LINKEDIN:
        return f"https://www.{host}/company/{handle}"
    if platform.key is SocialPlatform.YOUTUBE:
        return f"https://www.{host}/@{handle}"
    return f"https://www.{host}/{handle}"

"""Finding a company's public social posts through Google, via Gemini.

The platforms themselves show a guest nothing: Facebook, Instagram and X
each answer an anonymous browser with a sign-in wall (checked 9 December
2026, see `browser.py`). What they cannot hide is what Google has indexed
-- a post's permalink, its caption or the first line of it, and sometimes a
date -- and Gemini's Google Search tool is the one lawful, already
configured way this product has of asking Google a question.

So this module asks, per watched company: find public Instagram, Facebook
and X posts by or about them. The reply is JSON the model writes from the
search results it was handed, plus the list of sources it was handed, and
the second half is what keeps the first honest. A URL whose host appears
among the search sources is marked as found in results; one the model
wrote without a source behind it is kept, because it may well be real, but
is marked as the model's own and never claimed as more.

**Nothing from this module is written to the database, ever.** The Gemini
API terms (https://ai.google.dev/gemini-api/terms) forbid storing, caching,
analysing or learning from grounded results and forbid building an index
from the links they return. Until 17 December 2026 this module wrote what
it found to `company_social_profiles` and `social_posts` and a nightly job
fed them to analysis; that path is gone, the rows it wrote are removed by
migration e3f4a5b6c7d8, and what remains here is the search itself -- a
`Report` that lives only in the response to the reader who asked for it.
A caller that opens a session on these results is breaking the terms, and
`tests/test_social_search.py` fails if one is written.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlsplit

import httpx

from app.analysis.charter import system_prompt
from app.logging import get_logger
from app.models.enums import LlmPurpose, SocialPlatform
from app.models.user import TrackedCompany
from app.social import platforms

log = get_logger("social")

#: Gemini's own search tool. One grounded request per call, each spent
#: when a reader asks, never on a timer.
GOOGLE_SEARCH_TOOL = [{"google_search": {}}]

MAX_TOKENS = 2400

TASK = """Your task: find recent PUBLIC social media posts by or about one company.

Use the search tool. Look on Instagram (instagram.com/p/ and instagram.com/reel/), \
Facebook (facebook.com) and X (x.com, twitter.com). Posts BY the company's own \
accounts matter most; posts ABOUT it by others are worth listing too and must be \
marked as such.

Rules:
- Only list a URL that appeared in a search result you were given. Never \
construct, guess or complete a URL.
- "text" is the caption or snippet exactly as the search result showed it. \
Do not paraphrase it and do not add to it.
- "date" is the date the result showed, as YYYY-MM-DD, or null. Never guess.
- "account" is the posting account's handle when the result shows it, else null.
- "by" is true when the post is from the company's own account, false when it \
is somebody else writing about the company.
- An empty list is a normal answer. Do not pad it.

Return JSON exactly:
{"posts": [{"url": "...", "platform": "instagram|facebook|x", "account": "...", \
"text": "...", "date": "YYYY-MM-DD", "by": true}]}"""


@dataclass
class Found:
    """One post, as the search described it."""

    url: str
    platform: SocialPlatform
    post_id: str
    handle: str
    text: str
    published_at: dt.datetime | None = None
    by_company: bool = True
    #: True when the URL's host was among the sources the search returned.
    in_results: bool = False


@dataclass
class Report:
    """What one pass did for one company."""

    found: list[Found] = field(default_factory=list)
    queries: list[str] = field(default_factory=list)
    limitation: str = ""

    @property
    def ok(self) -> bool:
        return not self.limitation


# -- reading a permalink ------------------------------------------------------

#: Post permalinks per platform. The first group is the account where the
#: URL carries one, the last is the post id. Anchored: a profile page, a
#: hashtag page or a share button must not read as a post.
_INSTAGRAM = re.compile(r"^/(?:([A-Za-z0-9._]{2,30})/)?(?:p|reel|reels|tv)/([A-Za-z0-9_-]{5,})/?$")
_X = re.compile(r"^/([A-Za-z0-9_]{1,15})/status(?:es)?/(\d{5,})/?$")
_FACEBOOK_PATH = re.compile(
    r"^/([A-Za-z0-9.\-]{2,})/(?:posts|videos|photos(?:/[a-z.]+)?)/(?:[^/]+/)?([A-Za-z0-9_-]{5,})/?$"
)
_FACEBOOK_SHARE = re.compile(r"^/(?:share|reel|watch)/(?:[prv]/)?([A-Za-z0-9_-]{5,})/?$")

#: What the account is recorded as when a permalink does not carry one.
#: Instagram's /p/ links never do. A real handle is read from the model's
#: "account" field when it gave one; this is the fallback, and it is a word
#: rather than a blank so the unique constraint still de-duplicates.
UNKNOWN_HANDLE = "unknown"


def parse_post(url: str) -> tuple[SocialPlatform, str | None, str] | None:
    """(platform, account or None, post id) for a post permalink, else None."""
    platform = platforms.for_url(url)
    if platform is None:
        return None
    parts = urlsplit(url)
    path = parts.path or "/"

    if platform.key is SocialPlatform.INSTAGRAM:
        match = _INSTAGRAM.match(path)
        return (platform.key, match.group(1), match.group(2)) if match else None

    if platform.key is SocialPlatform.X:
        match = _X.match(path)
        return (platform.key, match.group(1), match.group(2)) if match else None

    if platform.key is SocialPlatform.FACEBOOK:
        match = _FACEBOOK_PATH.match(path)
        if match:
            return platform.key, match.group(1), match.group(2)
        match = _FACEBOOK_SHARE.match(path)
        if match:
            return platform.key, None, match.group(1)
        query = parse_qs(parts.query)
        for key in ("fbid", "story_fbid", "v"):
            if query.get(key):
                return platform.key, None, query[key][0]
        return None

    return None


def _clean_url(url: str) -> str:
    """Drop tracking parameters; keep the ones that identify a Facebook post."""
    parts = urlsplit(url.strip())
    keep = {k: v for k, v in parse_qs(parts.query).items() if k in {"fbid", "story_fbid", "v"}}
    query = "&".join(f"{k}={v[0]}" for k, v in keep.items())
    return parts._replace(query=query, fragment="").geturl()


def _date(value) -> dt.datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return dt.datetime.strptime(value.strip()[:10], "%Y-%m-%d").replace(tzinfo=dt.UTC)
    except ValueError:
        return None


# -- what the search returned --------------------------------------------------


def resolve(uri: str, timeout: float = 10.0) -> str | None:
    """The page a grounding redirect points at, without fetching the page.

    Gemini cites its sources through its own redirect URLs. One request with
    redirects switched off reads the Location header and nothing else, so
    the platform is never fetched -- only Google's redirector is.
    """
    try:
        response = httpx.get(uri, follow_redirects=False, timeout=timeout)
    except httpx.HTTPError:
        return None
    location = response.headers.get("location")
    return location if location else None


def parse(payload: dict | None, result_hosts: set[str]) -> list[Found]:
    """Posts out of the model's JSON, keeping only real permalinks."""
    if not payload or not isinstance(payload.get("posts"), list):
        return []

    found: list[Found] = []
    seen: set[tuple[SocialPlatform, str]] = set()
    for raw in payload["posts"]:
        if not isinstance(raw, dict) or not isinstance(raw.get("url"), str):
            continue
        url = _clean_url(raw["url"])
        parsed = parse_post(url)
        if parsed is None:
            continue
        platform, account, post_id = parsed
        if (platform, post_id) in seen:
            continue
        seen.add((platform, post_id))

        handle = str(raw.get("account") or account or UNKNOWN_HANDLE).strip().lstrip("@")[:120]
        found.append(
            Found(
                url=url,
                platform=platform,
                post_id=post_id,
                handle=handle or UNKNOWN_HANDLE,
                text=str(raw.get("text") or "").strip()[:4000],
                published_at=_date(raw.get("date")),
                by_company=bool(raw.get("by", True)),
                in_results=_host_of(url) in result_hosts,
            )
        )
    return found


def _host_of(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _prompt(company: TrackedCompany) -> tuple[str, list[str]]:
    """The question, and the search terms it is built from (for the log)."""
    terms = [company.name]
    where = ", ".join(part for part in (company.sector, company.head_office) if part)
    user = (
        f'Company: "{company.name}"'
        + (f" ({where}, Pakistan)" if where else " (Pakistan)")
        + (f"\nWebsite: {company.website}" if company.website else "")
        + "\n\n"
        + TASK
    )
    return user, terms


# -- the pass -----------------------------------------------------------------


def discover(company: TrackedCompany, client=None, resolver=resolve) -> Report:
    """Ask Google, through Gemini, for this company's public posts.

    Gemini directly rather than through `llm.client_for`: the search tool
    is Gemini's, and a Groq fallback would answer from memory, which is the
    one thing this module exists not to store.
    """
    from app.analysis.gemini_client import GeminiClient

    client = client or GeminiClient()
    if not client.configured:
        return Report(limitation="No Gemini key is configured, so nothing can be searched.")

    report = Report()
    user, terms = _prompt(company)
    report.queries = terms

    result = client.complete(
        system_prompt(),
        user,
        LlmPurpose.ANALYSIS,
        json_object=True,
        max_tokens=MAX_TOKENS,
        tools=GOOGLE_SEARCH_TOOL,
    )
    if not result.ok:
        report.limitation = f"The search did not complete: {result.error or 'no reply'}."
        return report

    # Which hosts the search actually surfaced. The redirector is followed
    # one hop, never the platform.
    hosts: set[str] = set()
    for source in result.sources:
        uri = source.get("uri") or ""
        target = resolver(uri) if "grounding-api-redirect" in uri else uri
        if target:
            hosts.add(_host_of(target))

    report.found = parse(result.data, hosts)
    if not report.found:
        report.limitation = (
            "The search returned no post permalinks for this company. Google "
            "indexes only what the platforms let it see, and for a small "
            "company that is often nothing."
        )
    return report

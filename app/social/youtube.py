"""Reading a competitor's uploads, through YouTube's own API.

The only one of the five platforms offering a lawful, free way to read
another company's public posts. An API key from the Google Cloud console --
no review, no account linking, no payment -- against a default quota of
10,000 units a day, of which one company's uploads costs two.

**Two units, and then one.** `channels.list` resolves a handle to a channel
id and hands back the uploads playlist, at one unit. `playlistItems.list`
reads that playlist, at one more. The channel id is then stored on the
profile, so every later pass costs a single unit -- a handle can be changed
by its owner and a channel id cannot, which makes it both cheaper and more
correct to key on.

**Statistics are a third call, and are now made.** `videos.list` adds view,
like and comment counts at one unit per fifty videos.

This was deliberately left out at first, on the grounds that the counts move
constantly, that fetching them means rewriting rows on every pass, and that
§5 wants to know *what a competitor announced* before it wants to know who
watched. That reasoning held until the engagement arithmetic was built --
`app/social/engagement.py` reads exactly these three columns, and without
this call it would have had nothing to read and would have reported "no
figures collected" forever. A feature that is honest about being empty is
still empty.

The original objection was right about the cost and is accepted: a pass
rewrites the counts on existing rows, by design, because a count that is
not refreshed is not a trend. One unit per fifty videos against a daily
10,000 makes that affordable.

**No key is a state, not an error.** A deployment without one gets a plain
report saying so, in the same shape as a platform that offers no method at
all. Nothing here raises because somebody has not signed up for something.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

import httpx

from app.config import get_settings
from app.logging import get_logger
from app.models.enums import SocialPlatform

log = get_logger("youtube")

API_BASE = "https://www.googleapis.com/youtube/v3"

#: What a pass costs, for the admin page and for anybody sizing a run. Both
#: calls are list methods, and a list method costs one unit.
UNITS_PER_CHANNEL_LOOKUP = 1
UNITS_PER_PAGE_OF_UPLOADS = 1
#: `videos.list` costs one unit per call and takes up to fifty ids at once,
#: so one page of uploads is one more unit.
UNITS_PER_PAGE_OF_STATISTICS = 1

#: What `videos.list` accepts in a single `id` parameter.
STATISTICS_BATCH = 50

#: The platform this module serves. Named so a reader of `app/social/` can
#: see at a glance that only one of the five has a collector behind it.
PLATFORM = SocialPlatform.YOUTUBE


@dataclass
class Upload:
    """One public video, as the API describes it."""

    video_id: str
    title: str
    description: str
    published_at: dt.datetime | None

    #: None means the API did not return it, which is not the same as zero
    #: and must never be stored as one. A video with likes hidden by its
    #: owner is the ordinary case, not an error.
    view_count: int | None = None
    like_count: int | None = None
    comment_count: int | None = None

    @property
    def url(self) -> str:
        return f"https://www.youtube.com/watch?v={self.video_id}"

    @property
    def post_id(self) -> str:
        """What the shared store keys on, whichever platform a post is from."""
        return self.video_id


@dataclass
class Collected:
    """The result of one pass over one channel."""

    uploads: list[Upload] = field(default_factory=list)
    #: Resolved channel id, so the caller can store it and skip the lookup
    #: next time.
    channel_id: str | None = None
    #: Why nothing came back, when nothing did. Empty on success.
    limitation: str = ""
    #: Quota spent, so a run can be costed rather than estimated.
    units_spent: int = 0

    @property
    def ok(self) -> bool:
        return not self.limitation


class YouTubeClient:
    """A thin wrapper over the two endpoints this needs.

    Deliberately not a singleton built at import time: importing this module
    has to work on a machine with no key, because the tests and `--help`
    both do it.
    """

    def __init__(self, api_key: str | None = None, timeout: float | None = None) -> None:
        settings = get_settings()
        self._api_key = (
            api_key if api_key is not None else settings.youtube_api_key.get_secret_value()
        )
        self.timeout = timeout if timeout is not None else settings.youtube_timeout_seconds

    @property
    def configured(self) -> bool:
        return bool(self._api_key)

    def _get(self, path: str, params: dict) -> tuple[dict | None, str]:
        """One GET. Returns (payload, error) and never raises.

        The key travels as a query parameter, which is what this API expects.
        It never reaches a log line or an error message: `app/logging.py`
        redacts it from anything that slips through, and `secret_values()` in
        the settings is what tells it to.
        """
        try:
            response = httpx.get(
                f"{API_BASE}/{path}",
                params={**params, "key": self._api_key},
                timeout=self.timeout,
            )
        except httpx.TimeoutException:
            return None, f"YouTube did not answer within {self.timeout}s."
        except httpx.HTTPError as exc:
            return None, f"Could not reach YouTube: {type(exc).__name__}"

        if response.status_code == 403:
            # Almost always the daily quota, occasionally a key restricted to
            # the wrong API. Both are the operator's to fix, and neither is
            # worth retrying today.
            return None, (
                "YouTube refused the request (403). Usually the daily quota of "
                "10,000 units, which resets at midnight Pacific time."
            )
        if response.status_code == 404:
            return None, "YouTube has no such channel."
        if response.status_code >= 400:
            return None, f"YouTube answered HTTP {response.status_code}."

        try:
            return response.json(), ""
        except ValueError:
            return None, "YouTube's reply was not JSON."

    # -- the two calls -------------------------------------------------------

    def uploads_playlist(self, handle: str) -> tuple[str | None, str | None, str]:
        """Resolve a handle to (channel_id, uploads_playlist_id, error).

        One quota unit. `forHandle` is the cheap way in: searching for the
        channel by name would cost a hundred units and return a guess, which
        is the wrong answer twice over.
        """
        payload, error = self._get(
            "channels", {"part": "contentDetails", "forHandle": handle.lstrip("@")}
        )
        if error:
            return None, None, error

        items = (payload or {}).get("items") or []
        if not items:
            return None, None, f"YouTube has no channel with the handle {handle!r}."

        channel = items[0]
        playlist = (
            (channel.get("contentDetails") or {}).get("relatedPlaylists", {}).get("uploads")
        )
        if not playlist:
            return channel.get("id"), None, "That channel publishes no uploads playlist."
        return channel.get("id"), playlist, ""

    def uploads_by_channel_id(self, channel_id: str) -> tuple[str | None, str]:
        """The uploads playlist for a channel whose id we already hold."""
        payload, error = self._get("channels", {"part": "contentDetails", "id": channel_id})
        if error:
            return None, error
        items = (payload or {}).get("items") or []
        if not items:
            return None, "That channel no longer exists."
        playlist = (
            (items[0].get("contentDetails") or {}).get("relatedPlaylists", {}).get("uploads")
        )
        if not playlist:
            return None, "That channel publishes no uploads playlist."
        return playlist, ""

    def playlist_items(self, playlist_id: str, limit: int) -> tuple[list[Upload], str]:
        """The most recent uploads on a playlist. One quota unit."""
        payload, error = self._get(
            "playlistItems",
            {"part": "snippet", "playlistId": playlist_id, "maxResults": min(limit, 50)},
        )
        if error:
            return [], error

        uploads: list[Upload] = []
        for item in (payload or {}).get("items") or []:
            snippet = item.get("snippet") or {}
            video_id = (snippet.get("resourceId") or {}).get("videoId")
            if not video_id:
                continue
            uploads.append(
                Upload(
                    video_id=video_id,
                    title=(snippet.get("title") or "").strip(),
                    description=(snippet.get("description") or "").strip(),
                    published_at=_parsed(snippet.get("publishedAt")),
                )
            )
        return uploads, ""


    def statistics(self, video_ids: list[str]) -> tuple[dict[str, dict], str]:
        """View, like and comment counts for up to fifty videos. One unit.

        Returned keyed by video id rather than as a list, because the API
        omits videos it cannot return rather than returning a placeholder --
        a private or deleted video simply is not in the reply, and zipping
        the answer against the request would silently shift every count onto
        the wrong video.

        A count the API does not return stays absent. Owners can hide like
        counts, comments can be disabled, and both are ordinary states that
        must not be recorded as zero.
        """
        if not video_ids:
            return {}, ""

        payload, error = self._get(
            "videos",
            {"part": "statistics", "id": ",".join(video_ids[:STATISTICS_BATCH])},
        )
        if error:
            return {}, error

        counts: dict[str, dict] = {}
        for item in (payload or {}).get("items") or []:
            video_id = item.get("id")
            if not video_id:
                continue
            stats = item.get("statistics") or {}
            counts[video_id] = {
                "view_count": _count(stats.get("viewCount")),
                "like_count": _count(stats.get("likeCount")),
                "comment_count": _count(stats.get("commentCount")),
            }
        return counts, ""


def collect(
    handle: str,
    channel_id: str | None = None,
    client: YouTubeClient | None = None,
    limit: int | None = None,
) -> Collected:
    """Read one channel's recent uploads.

    `channel_id` skips the handle lookup and halves the quota cost. Pass it
    whenever the profile already holds one.
    """
    settings = get_settings()
    client = client or YouTubeClient()
    limit = limit or settings.youtube_max_items

    if not client.configured:
        return Collected(
            limitation=(
                "No YouTube API key is configured, so nothing is collected. A "
                "key is free from the Google Cloud console and needs no "
                "review; see .env.example."
            )
        )

    spent = 0
    if channel_id:
        playlist, error = client.uploads_by_channel_id(channel_id)
        spent += UNITS_PER_CHANNEL_LOOKUP
    else:
        channel_id, playlist, error = client.uploads_playlist(handle)
        spent += UNITS_PER_CHANNEL_LOOKUP

    if error or not playlist:
        return Collected(
            channel_id=channel_id,
            limitation=error or "That channel publishes no uploads playlist.",
            units_spent=spent,
        )

    uploads, error = client.playlist_items(playlist, limit)
    spent += UNITS_PER_PAGE_OF_UPLOADS
    if error:
        return Collected(channel_id=channel_id, limitation=error, units_spent=spent)

    # Counts last, and never fatally. Uploads without engagement figures are
    # most of what this product is for -- what a competitor announced -- so a
    # statistics call that fails must not throw away the titles that did
    # arrive. The figures are simply absent, which is a state everything
    # downstream already handles.
    if uploads:
        counts, stats_error = client.statistics([upload.video_id for upload in uploads])
        spent += UNITS_PER_PAGE_OF_STATISTICS
        if stats_error:
            log.info("youtube statistics unavailable", extra={"why": stats_error})
        for upload in uploads:
            found = counts.get(upload.video_id)
            if not found:
                continue
            upload.view_count = found["view_count"]
            upload.like_count = found["like_count"]
            upload.comment_count = found["comment_count"]

    log.info(
        "youtube uploads collected",
        extra={"handle": handle, "count": len(uploads), "units": spent},
    )
    return Collected(uploads=uploads, channel_id=channel_id, units_spent=spent)


def _parsed(value: str | None) -> dt.datetime | None:
    """YouTube's RFC 3339 timestamps, as aware datetimes."""
    if not value:
        return None
    try:
        return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _count(value) -> int | None:
    """One statistic, as an integer, or None when there is not one.

    The API returns these as strings and omits the field entirely where the
    owner has hidden it. Absent stays absent: a video with likes hidden has
    an unknown number of likes, not nought, and storing a zero would hand
    `app/social/engagement.py` a figure nobody measured.
    """
    if value is None:
        return None
    try:
        count = int(value)
    except (TypeError, ValueError):
        return None
    return count if count >= 0 else None

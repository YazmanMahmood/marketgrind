"""Reading a competitor's public Instagram profile as a guest, with instaloader.

This is the second path in this product that does not fetch as itself (the
first is `browser.py`, for LinkedIn). instaloader presents itself to
Instagram as an ordinary browser and reads the profile endpoints the web
app uses; Instagram's terms forbid automated collection, and the sanctioned
route -- Business Discovery, through a Meta app and an Instagram Business
account of our own -- is the one `platforms.py` describes in its setup note.

**Why it exists anyway.** The product's built path for Instagram captions is
Gemini's Google Search grounding (`search.py`), and on 18 December 2026 that
turned out to need a paid Gemini tier. The user chose this as the interim:
"use instaloader for now, we will change it later once I get Google Cloud
credits." `INSTAGRAM_COLLECTION` is the switch; it is on because that was
the decision, and the comment beside it in `app/config.py` says so.

**What a guest can read, checked 18 December 2026.** A public profile's
recent posts with caption, shortcode, date, like and comment counts, and a
view count on videos, at four to nine seconds a profile. A private profile
answers "login required" and is reported as private. Anonymous reading is
throttled hard -- a handful of requests from one address brings a 401
"please wait a few minutes" -- so profiles are read one at a time with a
pause between them, one page of posts each, and a refusal is a limitation on
the account rather than a retry.

**Never signed in.** A signed-in session reaches more and raises the
throttle, and the account it uses is what Instagram bans. There is no
setting for credentials and no code path that signs in;
`tests/test_social_instagram.py` reads this file and fails if one appears.

**What a post is here.** The shortcode is Instagram's own stable id and
gives the permalink. The caption is their wording, stored as the body with
no title, which is the shape `analyse.py` already reads for a video with a
description. A like count Instagram hides comes back from instaloader as a
negative number and is stored as nothing known, never as zero.
"""

from __future__ import annotations

import datetime as dt
import time
from dataclasses import dataclass, field
from typing import Callable

from app.config import get_settings
from app.logging import get_logger

log = get_logger("social")

SWITCHED_OFF = (
    "Instagram reading is switched off (INSTAGRAM_COLLECTION). Its terms forbid "
    "automated collection; turning the guest reader on is the operator's decision."
)


@dataclass
class Post:
    """One public post, as the profile page describes it to a guest.

    The same surface as `youtube.Upload` and `browser.Post`, so `collect.store`
    needs no third branch.
    """

    shortcode: str
    caption: str
    published_at: dt.datetime | None
    #: None means the count was hidden or not returned, which is not zero.
    like_count: int | None = None
    comment_count: int | None = None
    view_count: int | None = None
    is_video: bool = False

    @property
    def url(self) -> str:
        return f"https://www.instagram.com/p/{self.shortcode}/"

    @property
    def post_id(self) -> str:
        return self.shortcode

    @property
    def title(self) -> str:
        return ""

    @property
    def description(self) -> str:
        return self.caption


@dataclass
class Collected:
    """One pass over one profile."""

    posts: list[Post] = field(default_factory=list)
    #: Instagram's numeric id for the account, stable across renames.
    account_id: str | None = None
    #: Why nothing (or not everything) came back. Empty on success.
    limitation: str = ""

    @property
    def ok(self) -> bool:
        return not self.limitation


# -- pacing -------------------------------------------------------------------

#: When the last profile was read, in this process. Anonymous reading is
#: throttled per address, so two profiles are never read back to back.
_last_read_at: float | None = None


def _pace(pause: float, clock: Callable[[], float], sleeper: Callable[[float], None]) -> None:
    global _last_read_at
    now = clock()
    if _last_read_at is not None:
        remaining = pause - (now - _last_read_at)
        if remaining > 0:
            sleeper(remaining)
    _last_read_at = clock()


def reset_pacing() -> None:
    """For tests, and for nothing else."""
    global _last_read_at
    _last_read_at = None


# -- the one place instaloader is touched -------------------------------------


def _read(handle: str, limit: int, timeout: float) -> tuple[str, bool, list[Post]]:
    """Profile id, whether it is private, and up to `limit` recent posts.

    Imported here rather than at module level: instaloader is only needed
    when the switch is on, and importing it builds a requests session.
    """
    import instaloader

    loader = instaloader.Instaloader(
        quiet=True,
        download_pictures=False,
        download_videos=False,
        download_video_thumbnails=False,
        download_comments=False,
        save_metadata=False,
        compress_json=False,
        max_connection_attempts=1,
        request_timeout=timeout,
    )
    profile = instaloader.Profile.from_username(loader.context, handle)
    account_id = str(profile.userid)
    if profile.is_private:
        return account_id, True, []

    posts: list[Post] = []
    for item in profile.get_posts():
        posts.append(
            Post(
                shortcode=item.shortcode,
                caption=item.caption or "",
                published_at=_utc(item.date_utc),
                like_count=_count(item.likes),
                comment_count=_count(item.comments),
                view_count=_count(item.video_view_count) if item.is_video else None,
                is_video=bool(item.is_video),
            )
        )
        if len(posts) >= limit:
            break
    return account_id, False, posts


def _utc(value: dt.datetime | None) -> dt.datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=dt.UTC)


def _count(value) -> int | None:
    """instaloader hands back -1 for a count Instagram hid."""
    if value is None:
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


# -- reading one account ----------------------------------------------------------


def collect(
    handle: str,
    *,
    reader: Callable[[str, int, float], tuple[str, bool, list[Post]]] = _read,
    clock: Callable[[], float] = time.monotonic,
    sleeper: Callable[[float], None] = time.sleep,
) -> Collected:
    """Read one public profile's recent posts, if the operator allows it.

    Every refusal is a limitation with the reason, never an exception: a
    private profile, an account that does not exist, Instagram asking for a
    sign-in, and Instagram throttling the address are all ordinary outcomes
    of asking a platform that would rather not be asked.
    """
    settings = get_settings()
    if not settings.instagram_collection:
        return Collected(limitation=SWITCHED_OFF)

    from instaloader import exceptions as problems

    _pace(settings.instagram_pause_seconds, clock, sleeper)
    try:
        account_id, private, posts = reader(
            handle, settings.instagram_max_posts, settings.instagram_timeout_seconds
        )
    except problems.ProfileNotExistsException:
        return Collected(limitation=f"Instagram has no account named @{handle}.")
    except problems.TooManyRequestsException as exc:
        return Collected(limitation=_throttled(exc))
    except problems.LoginRequiredException as exc:
        if "private" in str(exc).lower():
            return Collected(limitation=_private(handle))
        return Collected(
            limitation=(
                "Instagram asked for a sign-in before showing this profile to a "
                "guest. Nothing here signs in."
            )
        )
    except problems.ConnectionException as exc:
        if "wait a few minutes" in str(exc).lower() or "401" in str(exc) or "429" in str(exc):
            return Collected(limitation=_throttled(exc))
        return Collected(limitation=f"Instagram could not be read: {_short(exc)}.")
    except problems.InstaloaderException as exc:
        return Collected(limitation=f"Instagram could not be read: {_short(exc)}.")
    except Exception as exc:  # noqa: BLE001 -- a collector must not take the pass down
        log.warning("instagram read failed", extra={"handle": handle, "error": str(exc)[:200]})
        return Collected(limitation=f"Instagram could not be read: {_short(exc)}.")

    if private:
        return Collected(account_id=account_id, limitation=_private(handle))
    return Collected(posts=posts, account_id=account_id)


def _private(handle: str) -> str:
    return f"@{handle} is a private account; its posts are shown only to approved followers."


def _throttled(exc: Exception) -> str:
    return (
        "Instagram is throttling guest reading from this address right now "
        f"({_short(exc)}). The account will be tried again on the next pass."
    )


def _short(exc: Exception) -> str:
    return " ".join(str(exc).split())[:160] or type(exc).__name__

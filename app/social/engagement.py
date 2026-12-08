"""What a competitor's audience did with what they posted.

The last item of §5 that was still unbuilt, and the only one with no model
anywhere near it. Views, likes and comments are already stored against each
post; this is arithmetic over them. Asking Gemini to characterise a trend it
could not check would be inventing a finding, and the figures are right here.

Four judgements decide everything below, and they are all about refusing to
say more than the numbers support.

**A median, not a mean.** One video that happened to travel is not what this
channel typically gets, and an average lets it claim otherwise. A competitor
with four uploads at two hundred views and one at fifty thousand is a
competitor with a typical reach of two hundred, and "10,160 views on average"
would be true arithmetic and a false description.

**A missing metric is missing, not zero.** Platforms differ in what they
expose, and to whom. Counting an absent view count as nought drags every
median towards zero and makes a channel look like it is dying when all that
happened is that an API stopped returning a field. Each figure is computed
only over the posts that actually carry it, and says how many that was.

**A trend needs enough posts to be a trend.** Two uploads a month apart are
two data points, and the difference between them is as likely to be what the
videos were about as anything. Below `MIN_POSTS_FOR_TREND` the direction is
simply not reported -- the figures still are.

**A small move is not a direction.** Engagement is noisy. A change inside
`STEADY_BAND` reads as steady rather than as a rise, because telling somebody
their rival is gaining ground on the strength of nine per cent is how a
dashboard teaches its reader to ignore it.
"""

from __future__ import annotations

import datetime as dt
import statistics
from dataclasses import dataclass

from app.models.social import SocialPost

#: Below this, no direction is reported. Four is two halves of two, which is
#: the fewest that can be compared at all without the comparison being one
#: post against one post.
MIN_POSTS_FOR_TREND = 4

#: A change smaller than this reads as steady. Engagement moves around for
#: reasons that have nothing to do with a company's strategy -- a holiday, a
#: platform's recommendations, what the video happened to be about.
STEADY_BAND = 0.15


@dataclass
class Figure:
    """One metric, with the honesty of its own denominator attached.

    `counted` is how many posts carried this metric at all. A typical view
    count drawn from two posts out of twenty is a different claim from one
    drawn from all twenty, and the interface needs to say which it has.
    """

    typical: float
    counted: int

    @property
    def thin(self) -> bool:
        """Whether this rests on too little to lead with."""
        return self.counted < MIN_POSTS_FOR_TREND


@dataclass
class Engagement:
    """What the stored metrics say about a competitor's channel."""

    posts_counted: int
    #: Span from the oldest post counted to the newest, in days. None when
    #: fewer than two carry a date.
    window_days: int | None = None
    #: The typical gap between uploads. The thing a reader actually wants
    #: from "how active are they": once a week is a different competitor
    #: from once a quarter.
    cadence_days: float | None = None

    views: Figure | None = None
    likes: Figure | None = None
    comments: Figure | None = None

    #: "rising", "falling" or "steady", comparing the newer half of the
    #: window against the older. None when there is not enough to say.
    direction: str | None = None
    #: How far it moved, as a fraction of the older half. Carried alongside
    #: the direction rather than instead of it: a direction with no size is
    #: not actionable, and a size with no direction is not readable.
    change: float | None = None

    #: The post that travelled furthest, so a reader can go and look at what
    #: worked rather than take our word for the number.
    best_post_id: int | None = None
    best_post_url: str | None = None
    best_post_views: int | None = None

    #: Why a figure above is missing or thinner than it looks, said plainly.
    #: An empty panel and a panel with nothing to report look identical
    #: otherwise, and only one of them is anybody's to act on.
    limitation: str = ""


def summarise(posts: list[SocialPost]) -> Engagement | None:
    """Read the stored metrics for one competitor.

    Returns None when there are no posts at all -- the caller already has a
    sentence for that state, and a shape full of nulls would only have to be
    unpicked again on the other side.
    """
    if not posts:
        return None

    out = Engagement(posts_counted=len(posts))

    dated = sorted(
        (post for post in posts if post.published_at is not None),
        key=lambda post: _utc(post.published_at),
    )
    if len(dated) >= 2:
        span = _utc(dated[-1].published_at) - _utc(dated[0].published_at)
        out.window_days = max(span.days, 0)

        gaps = [
            (_utc(later.published_at) - _utc(earlier.published_at)).total_seconds()
            / 86400
            for earlier, later in zip(dated, dated[1:])
        ]
        # Median again, and for the same reason: one long silence between two
        # bursts should not be reported as the rhythm.
        out.cadence_days = round(statistics.median(gaps), 1)

    out.views = _figure(posts, "view_count")
    out.likes = _figure(posts, "like_count")
    out.comments = _figure(posts, "comment_count")

    out.direction, out.change = _trend(dated)
    _best(out, posts)
    out.limitation = _limitation(out, posts)
    return out


def _figure(posts: list[SocialPost], attribute: str) -> Figure | None:
    """The typical value of one metric, over the posts that carry it."""
    values = [
        getattr(post, attribute)
        for post in posts
        if getattr(post, attribute) is not None
    ]
    if not values:
        return None
    return Figure(typical=float(statistics.median(values)), counted=len(values))


def _trend(dated: list[SocialPost]) -> tuple[str | None, float | None]:
    """Newer half against older half, on whichever metric is best covered.

    One metric, not a blend. Views where we have them, likes otherwise.
    Mixing them would compare quantities that are not the same quantity, and
    a channel whose view counts stopped being returned halfway through the
    window would show a dramatic collapse that never happened.
    """
    for attribute in ("view_count", "like_count", "comment_count"):
        series = [
            float(getattr(post, attribute))
            for post in dated
            if getattr(post, attribute) is not None
        ]
        if len(series) < MIN_POSTS_FOR_TREND:
            continue

        half = len(series) // 2
        older = statistics.median(series[:half])
        newer = statistics.median(series[half:])
        if older <= 0:
            # Nothing to be a fraction of. A rise from zero is real, but it
            # is not a percentage, and reporting one would be a division by
            # zero dressed up as a finding.
            continue

        change = (newer - older) / older
        if abs(change) < STEADY_BAND:
            return "steady", change
        return ("rising" if change > 0 else "falling"), change

    return None, None


def _best(out: Engagement, posts: list[SocialPost]) -> None:
    """The post that travelled furthest, by the one metric worth ranking on."""
    with_views = [post for post in posts if post.view_count is not None]
    if not with_views:
        return
    best = max(with_views, key=lambda post: post.view_count or 0)
    out.best_post_id = best.id
    out.best_post_url = best.url
    out.best_post_views = best.view_count


def _limitation(out: Engagement, posts: list[SocialPost]) -> str:
    """Why the figures are thinner than they look, in one sentence.

    Ordered by what a reader can do about it. "No platform gives us these
    numbers" is the end of the matter; "not enough posts yet" resolves by
    itself; a thin denominator is worth saying because the figure shown is
    real but rests on less than the post count suggests.
    """
    if out.views is None and out.likes is None and out.comments is None:
        return (
            "No engagement figures have been collected for these posts. The "
            "platforms we can read do not always return them."
        )

    if out.direction is None:
        if len(posts) < MIN_POSTS_FOR_TREND:
            return (
                f"{len(posts)} post(s) collected. A trend needs at least "
                f"{MIN_POSTS_FOR_TREND} before it is worth reporting."
            )
        return (
            "Too few posts carry the same metric to compare one period "
            "against another."
        )

    covered = out.views or out.likes or out.comments
    if covered is not None and covered.counted < out.posts_counted:
        return (
            f"Figures are from the {covered.counted} of {out.posts_counted} "
            "posts that carry them."
        )
    return ""


def _utc(value: dt.datetime) -> dt.datetime:
    """Stored timestamps are timezone-aware, except where they are not.

    A naive datetime reaching arithmetic against an aware one raises, and the
    failure surfaces as a competitor panel that will not load rather than as
    anything that points here.
    """
    return value if value.tzinfo is not None else value.replace(tzinfo=dt.UTC)

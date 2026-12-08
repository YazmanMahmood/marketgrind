"""Engagement arithmetic over what a competitor published.

No database and no model: `summarise` takes a list of posts and returns
figures. Every test here is the same concern from a different angle —
refusing to say more than the numbers support.

The four rules, and what each is protecting against:

  median not mean        one video that travelled is not a typical reach
  missing is not zero    an API that stopped returning a field is not a
                         channel that stopped being watched
  a trend needs posts    two uploads are two data points, not a direction
  a small move is noise  reporting 9% as a rise teaches a reader that the
                         panel is not worth reading

`tests/test_api.py` holds the matching rule one layer up: the wire schema
keeps these metrics nullable, so a client cannot be handed a zero that was
really a silence.
"""

from __future__ import annotations

import datetime as dt

from app.models.social import SocialPost
from app.social.engagement import MIN_POSTS_FOR_TREND, STEADY_BAND, summarise

NOW = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)


def post(
    identifier: int,
    *,
    days_ago: int = 0,
    views: int | None = None,
    likes: int | None = None,
    comments: int | None = None,
) -> SocialPost:
    return SocialPost(
        id=identifier,
        profile_id=1,
        platform_post_id=f"p{identifier}",
        url=f"https://youtube.invalid/watch?v={identifier}",
        title=f"Upload {identifier}",
        published_at=NOW - dt.timedelta(days=days_ago),
        view_count=views,
        like_count=likes,
        comment_count=comments,
    )


# -- a typical figure --------------------------------------------------------


def test_one_video_that_travelled_does_not_become_the_typical_reach() -> None:
    """The mean of these is 10,160 and the median is 200. A channel that
    usually gets two hundred views is not a channel with a reach of ten
    thousand, and the average is the arithmetic that says otherwise."""
    posts = [
        post(1, days_ago=40, views=200),
        post(2, days_ago=30, views=200),
        post(3, days_ago=20, views=200),
        post(4, days_ago=10, views=200),
        post(5, days_ago=1, views=50_000),
    ]

    summary = summarise(posts)

    assert summary is not None
    assert summary.views is not None
    assert summary.views.typical == 200
    assert summary.views.typical != sum(p.view_count for p in posts) / len(posts)


def test_a_missing_metric_is_left_out_rather_than_counted_as_nothing() -> None:
    """Three posts at 300 views and two the platform told us nothing about.
    Counting the silent two as zero gives 180, which describes a channel
    that is not this one."""
    posts = [
        post(1, days_ago=5, views=300),
        post(2, days_ago=4, views=300),
        post(3, days_ago=3, views=300),
        post(4, days_ago=2, views=None),
        post(5, days_ago=1, views=None),
    ]

    summary = summarise(posts)

    assert summary is not None and summary.views is not None
    assert summary.views.typical == 300
    # And it says what it is drawn from, so "typical" cannot be read as
    # "across everything they posted".
    assert summary.views.counted == 3
    assert summary.posts_counted == 5


def test_a_metric_no_platform_returned_is_absent_not_zero() -> None:
    posts = [post(n, days_ago=n, views=100) for n in range(1, 6)]

    summary = summarise(posts)

    assert summary is not None
    assert summary.likes is None, "no likes were collected, so there is no figure"
    assert summary.comments is None


def test_a_figure_says_when_it_rests_on_very_little() -> None:
    posts = [post(1, days_ago=5, views=300)] + [
        post(n, days_ago=n, views=None) for n in range(2, 8)
    ]

    summary = summarise(posts)

    assert summary is not None and summary.views is not None
    assert summary.views.thin, "one post is not enough to lead with"


# -- direction ---------------------------------------------------------------


def test_a_channel_that_is_being_watched_more_reads_as_rising() -> None:
    posts = [
        post(1, days_ago=40, views=100),
        post(2, days_ago=30, views=100),
        post(3, days_ago=20, views=400),
        post(4, days_ago=10, views=400),
    ]

    summary = summarise(posts)

    assert summary is not None
    assert summary.direction == "rising"
    assert summary.change == 3.0


def test_a_channel_losing_its_audience_reads_as_falling() -> None:
    posts = [
        post(1, days_ago=40, views=1000),
        post(2, days_ago=30, views=1000),
        post(3, days_ago=20, views=250),
        post(4, days_ago=10, views=250),
    ]

    summary = summarise(posts)

    assert summary is not None
    assert summary.direction == "falling"
    assert summary.change == -0.75


def test_a_small_move_is_steady_rather_than_a_direction() -> None:
    """Engagement moves for reasons that have nothing to do with strategy.
    Reporting noise as a rise is how a dashboard teaches its reader that its
    findings are not worth reading."""
    posts = [
        post(1, days_ago=40, views=100),
        post(2, days_ago=30, views=100),
        post(3, days_ago=20, views=105),
        post(4, days_ago=10, views=105),
    ]

    summary = summarise(posts)

    assert summary is not None
    assert summary.direction == "steady"
    assert abs(summary.change) < STEADY_BAND


def test_two_posts_are_two_data_points_and_not_a_trend() -> None:
    summary = summarise(
        [post(1, days_ago=30, views=100), post(2, days_ago=1, views=900)]
    )

    assert summary is not None
    assert summary.direction is None, "a ninefold jump between two uploads is not a trend"
    # The figures are still reported. Refusing the direction is not a reason
    # to withhold what was actually collected.
    assert summary.views is not None
    assert str(MIN_POSTS_FOR_TREND) in summary.limitation


def test_a_rise_from_nothing_is_not_reported_as_a_percentage() -> None:
    """A division by zero dressed up as a finding. There is no metric here
    that supports a fraction, so none is published."""
    posts = [
        post(1, days_ago=40, views=0),
        post(2, days_ago=30, views=0),
        post(3, days_ago=20, views=500),
        post(4, days_ago=10, views=500),
    ]

    summary = summarise(posts)

    assert summary is not None
    assert summary.direction is None
    assert summary.change is None


def test_the_trend_is_read_off_one_metric_rather_than_a_blend() -> None:
    """Views where we have them. A channel whose view counts stopped being
    returned halfway through would otherwise show a collapse that is really
    an API changing its mind."""
    posts = [
        post(1, days_ago=40, views=100, likes=10),
        post(2, days_ago=30, views=100, likes=10),
        post(3, days_ago=20, views=100, likes=900),
        post(4, days_ago=10, views=100, likes=900),
    ]

    summary = summarise(posts)

    assert summary is not None
    # Steady on views, which is what it read. The likes explosion does not
    # drag the answer, because the two are not the same quantity.
    assert summary.direction == "steady"


def test_likes_are_used_when_no_view_counts_were_returned() -> None:
    posts = [
        post(1, days_ago=40, likes=10),
        post(2, days_ago=30, likes=10),
        post(3, days_ago=20, likes=40),
        post(4, days_ago=10, likes=40),
    ]

    summary = summarise(posts)

    assert summary is not None
    assert summary.direction == "rising"


# -- cadence and window ------------------------------------------------------


def test_how_often_they_post_is_the_typical_gap_not_the_average_one() -> None:
    """Three uploads in a fortnight and then a six-month silence averages to
    something nobody would recognise. The median gap is the rhythm."""
    posts = [
        post(1, days_ago=200, views=10),
        post(2, days_ago=14, views=10),
        post(3, days_ago=7, views=10),
        post(4, days_ago=0, views=10),
    ]

    summary = summarise(posts)

    assert summary is not None
    assert summary.cadence_days == 7.0
    assert summary.window_days == 200


def test_a_single_post_has_no_rhythm_and_says_so_by_omission() -> None:
    summary = summarise([post(1, days_ago=3, views=50)])

    assert summary is not None
    assert summary.cadence_days is None
    assert summary.window_days is None


def test_posts_with_no_date_do_not_break_the_arithmetic() -> None:
    undated = post(9, views=70)
    undated.published_at = None

    summary = summarise([post(1, days_ago=10, views=50), undated])

    assert summary is not None
    assert summary.views is not None, "an undated post still carries a view count"


# -- what travelled furthest -------------------------------------------------


def test_the_best_post_is_named_so_a_reader_can_go_and_look() -> None:
    posts = [
        post(1, days_ago=20, views=100),
        post(2, days_ago=10, views=9000),
        post(3, days_ago=1, views=300),
    ]

    summary = summarise(posts)

    assert summary is not None
    assert summary.best_post_id == 2
    assert summary.best_post_views == 9000
    assert summary.best_post_url.endswith("v=2")


def test_nothing_is_named_best_when_no_view_counts_exist() -> None:
    summary = summarise([post(1, days_ago=2, likes=4), post(2, days_ago=1, likes=9)])

    assert summary is not None
    assert summary.best_post_id is None


# -- saying what is missing --------------------------------------------------


def test_a_channel_with_no_metrics_at_all_explains_itself() -> None:
    """A blank panel and a panel with nothing to report look identical, and
    only one of them is anybody's to act on."""
    summary = summarise([post(n, days_ago=n) for n in range(1, 6)])

    assert summary is not None
    assert summary.views is None and summary.likes is None
    assert "do not always return them" in summary.limitation


def test_a_thin_denominator_is_stated_rather_than_hidden() -> None:
    posts = [post(n, days_ago=n, views=100) for n in range(1, 6)] + [
        post(n, days_ago=n) for n in range(6, 16)
    ]

    summary = summarise(posts)

    assert summary is not None
    assert "5 of 15" in summary.limitation


def test_no_posts_means_no_shape_to_unpick() -> None:
    assert summarise([]) is None

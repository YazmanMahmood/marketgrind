"""Tests for the collector's health bookkeeping and scheduling decisions.

No database: SQLAlchemy models can be built as plain objects, and the logic
under test here is arithmetic over their fields. The parts that genuinely need
Postgres -- storing an article, assigning a story -- are covered in Phase 10
once there is a test database to run against.
"""

from __future__ import annotations

import datetime as dt

from app.models.enums import Language, SourceMethod, SourceStatus
from app.models.source import Source
from app.sources.collector import (
    FAILURE_THRESHOLD,
    SLOW_RESPONSE_MS,
    _record_failure,
    _record_success,
)
from app.sources.schema import FetchOutcome


def make_source(**overrides) -> Source:
    defaults = dict(
        id=1,
        slug="brecorder-com",
        name="Business Recorder",
        domain="brecorder.com",
        tier="2",
        tier_rank=20,
        language=Language.ENGLISH,
        method=SourceMethod.RSS,
        feed_url="https://www.brecorder.com/feeds/markets",
        enabled=True,
        credibility=90,
        fetch_interval_minutes=30,
        timeout_seconds=30,
        max_retries=2,
        polite_delay_seconds=3,
        status=SourceStatus.UNKNOWN,
        consecutive_failures=0,
    )
    defaults.update(overrides)
    return Source(**defaults)


# -- success ----------------------------------------------------------------


def test_a_good_fetch_clears_the_failure_count() -> None:
    source = make_source(consecutive_failures=2, last_error="HTTP 503")
    _record_success(source, FetchOutcome(items=[], ok=True, status=200, elapsed_ms=400), 5)

    assert source.status == SourceStatus.OK
    assert source.consecutive_failures == 0
    assert source.last_error is None
    assert source.last_new_item_at is not None


def test_a_slow_source_is_marked_slow_rather_than_failing() -> None:
    """Slow is a different problem from broken, and the admin page should not
    confuse the two: a slow Tier 1 regulator still gets collected."""
    source = make_source()
    _record_success(
        source,
        FetchOutcome(items=[], ok=True, status=200, elapsed_ms=SLOW_RESPONSE_MS + 1),
        1,
    )
    assert source.status == SourceStatus.SLOW


def test_a_fetch_with_nothing_new_does_not_count_as_fresh_content() -> None:
    """last_new_item_at is what the 'silent source' check reads. A feed that
    returns 200 and the same ten articles forever must not look fresh."""
    source = make_source()
    _record_success(source, FetchOutcome(items=[], ok=True, status=200, elapsed_ms=200), 0)
    assert source.last_new_item_at is None
    assert source.status == SourceStatus.OK


# -- failure ----------------------------------------------------------------


def test_one_bad_night_is_not_a_broken_source() -> None:
    source = make_source()
    _record_failure(source, "timeout", None)
    assert source.consecutive_failures == 1
    assert source.status != SourceStatus.FAILING


def test_repeated_failures_mark_a_source_failing() -> None:
    source = make_source()
    for _ in range(FAILURE_THRESHOLD):
        _record_failure(source, "timeout", None)
    assert source.status == SourceStatus.FAILING
    assert source.consecutive_failures == FAILURE_THRESHOLD


def test_a_403_is_blocked_immediately_not_after_three_tries() -> None:
    """Being refused is not a transient error and retrying is not polite."""
    source = make_source()
    _record_failure(source, "HTTP 403", 403)
    assert source.status == SourceStatus.BLOCKED


def test_the_error_message_is_kept_for_the_admin_page() -> None:
    source = make_source()
    _record_failure(source, "ConnectTimeout: timed out after 30s", None)
    assert "ConnectTimeout" in source.last_error


def test_a_long_error_is_truncated_rather_than_overflowing_the_column() -> None:
    source = make_source()
    _record_failure(source, "x" * 5000, 500)
    assert len(source.last_error) <= 1000


# -- scheduling -------------------------------------------------------------


def test_sources_are_collected_most_credible_first() -> None:
    """If a run is cut short we would rather have the State Bank than a blog."""
    sources = [
        make_source(id=1, slug="techjuice", tier="5", tier_rank=50, credibility=60),
        make_source(id=2, slug="sbp", tier="1", tier_rank=10, credibility=100),
        make_source(id=3, slug="dawn", tier="2", tier_rank=20, credibility=90),
    ]
    sources.sort(key=lambda s: (s.tier_rank, -s.credibility))
    assert [s.slug for s in sources] == ["sbp", "dawn", "techjuice"]


def test_a_source_is_due_when_its_interval_has_elapsed() -> None:
    now = dt.datetime.now(dt.UTC)
    fresh = make_source(fetch_interval_minutes=30)
    fresh.last_attempt_at = now - dt.timedelta(minutes=5)
    stale = make_source(fetch_interval_minutes=30)
    stale.last_attempt_at = now - dt.timedelta(minutes=45)

    def is_due(source: Source) -> bool:
        if source.last_attempt_at is None:
            return True
        return now - source.last_attempt_at >= dt.timedelta(
            minutes=source.fetch_interval_minutes
        )

    assert is_due(stale)
    assert not is_due(fresh)
    assert is_due(make_source())  # never attempted

"""Tests for the collector's health bookkeeping and scheduling decisions.

No database: SQLAlchemy models can be built as plain objects, and the logic
under test here is arithmetic over their fields. The parts that genuinely need
Postgres -- storing an article, assigning a story -- are covered in Phase 10
once there is a test database to run against.
"""

from __future__ import annotations

import datetime as dt

from app.models.enums import Category, Language, SourceMethod, SourceStatus
from app.models.source import Source, SourceFetchLog
from app.sources.collector import (
    FAILURE_THRESHOLD,
    SLOW_RESPONSE_MS,
    RunStats,
    _record_failure,
    _record_success,
)
from app.sources.schema import FetchOutcome, RawItem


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


# -- one bad item does not lose the others ----------------------------------


class _Savepoint:
    """What `Session.begin_nested()` hands back: released on a clean exit,
    rolled back on an exception, which is then re-raised."""

    def __init__(self, session: "SavepointSession") -> None:
        self.session = session

    def __enter__(self) -> "_Savepoint":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        self.session.savepoints.append("rolled back" if exc_type else "released")
        return False


class SavepointSession:
    """Records savepoints, and counts the root rollbacks that must not happen.

    A real session's `rollback()` here would discard the fetch-log entry and
    every article stored for the source so far, which is exactly the bug.
    """

    def __init__(self) -> None:
        self.added: list = []
        self.savepoints: list[str] = []
        self.root_rollbacks = 0

    def add(self, row) -> None:
        self.added.append(row)

    def begin_nested(self) -> _Savepoint:
        return _Savepoint(self)

    def rollback(self) -> None:
        self.root_rollbacks += 1


class FakeHandler:
    def __init__(self, items, outcome: FetchOutcome | None = None) -> None:
        self.items = items
        self.outcome = outcome
        self.validators_seen: list = []

    def fetch(self, definition, client, validators=None):
        self.validators_seen.append(validators)
        if self.outcome is not None:
            return self.outcome
        return FetchOutcome(items=self.items, ok=True, status=200, elapsed_ms=120)


def test_one_bad_item_undoes_itself_and_nothing_else(monkeypatch) -> None:
    """Three items, the middle one malformed. The other two must survive, the
    fetch-log entry must survive, and the root transaction must never be
    rolled back -- that used to take the forty good articles with it and
    then report them as stored."""
    from app.sources import collector

    items = [
        RawItem(url=f"https://www.brecorder.com/news/{n}", title=f"Story {n}")
        for n in range(3)
    ]
    monkeypatch.setitem(collector.HANDLERS, SourceMethod.RSS, FakeHandler(items))

    def store_item(db, source, item, stats):
        if item.url.endswith("/1"):
            raise ValueError("malformed item")
        return object()

    monkeypatch.setattr(collector, "store_item", store_item)

    db = SavepointSession()
    stats = RunStats(run_id="run-1")
    collector.collect_source(db, make_source(category=Category.OTHER), None, stats)

    assert db.root_rollbacks == 0, "a root rollback discards every article stored so far"
    assert db.savepoints == ["released", "rolled back", "released"]
    assert stats.items_new == 2
    assert stats.sources_ok == 1 and stats.sources_failed == 0

    entry = db.added[0]
    assert isinstance(entry, SourceFetchLog)
    assert entry.ok is True
    assert entry.items_found == 3 and entry.items_new == 2


# -- conditional requests -------------------------------------------------------


def _collect_with(monkeypatch, source: Source, outcome: FetchOutcome):
    from app.sources import collector

    handler = FakeHandler(outcome.items, outcome=outcome)
    monkeypatch.setitem(collector.HANDLERS, SourceMethod.RSS, handler)
    monkeypatch.setattr(collector, "store_item", lambda db, source, item, stats: object())
    db = SavepointSession()
    stats = RunStats(run_id="run-304")
    collector.collect_source(db, source, None, stats)
    return db, stats, handler


def test_a_304_stores_nothing_new_and_is_not_an_error(monkeypatch) -> None:
    """The feed is the one we read last time. That is a success that cost
    the publisher nothing; it must not count as a failure, must not clear
    the "silent" clock, and must be visible as a 304 in the log."""
    before = dt.datetime(2026, 12, 10, tzinfo=dt.UTC)
    source = make_source(
        category=Category.OTHER, consecutive_failures=2, status=SourceStatus.FAILING,
        last_new_item_at=before, etag='"abc"',
    )

    db, stats, handler = _collect_with(
        monkeypatch, source,
        FetchOutcome(items=[], ok=True, status=304, elapsed_ms=40, not_modified=True),
    )

    entry = db.added[0]
    assert isinstance(entry, SourceFetchLog)
    assert entry.ok is True and entry.not_modified is True and entry.http_status == 304
    assert entry.items_found == 0 and entry.items_new == 0 and entry.error is None
    assert stats.sources_ok == 1 and stats.sources_failed == 0
    assert stats.sources_not_modified == 1 and stats.items_new == 0
    assert source.consecutive_failures == 0 and source.status == SourceStatus.OK
    assert source.last_new_item_at == before, "a 304 is not new content"
    assert source.etag == '"abc"', "a 304 carries no validators and must not erase ours"


def test_the_handler_is_handed_what_the_source_answered_last_time(monkeypatch) -> None:
    source = make_source(
        category=Category.OTHER, etag='"abc"', last_modified="Wed, 17 Dec 2026 06:00:00 GMT"
    )

    _, _, handler = _collect_with(
        monkeypatch, source, FetchOutcome(items=[], ok=True, status=200, elapsed_ms=40)
    )

    (seen,) = handler.validators_seen
    assert seen.etag == '"abc"'
    assert seen.last_modified == "Wed, 17 Dec 2026 06:00:00 GMT"


def test_a_changed_etag_is_saved_and_a_missing_one_keeps_the_old(monkeypatch) -> None:
    source = make_source(category=Category.OTHER, etag='"v1"', last_modified="old")

    _collect_with(
        monkeypatch, source,
        FetchOutcome(items=[], ok=True, status=200, elapsed_ms=40, etag='"v2"'),
    )
    assert source.etag == '"v2"'
    assert source.last_modified == "old", "a 200 without Last-Modified keeps the previous one"

    _collect_with(
        monkeypatch, source, FetchOutcome(items=[], ok=True, status=200, elapsed_ms=40)
    )
    assert source.etag == '"v2"', "a 200 without ETag keeps the previous one"


def test_a_failed_fetch_keeps_the_validators_too(monkeypatch) -> None:
    source = make_source(category=Category.OTHER, etag='"v1"')

    _collect_with(
        monkeypatch, source,
        FetchOutcome(items=[], ok=False, status=503, elapsed_ms=40, error="HTTP 503"),
    )
    assert source.etag == '"v1"'

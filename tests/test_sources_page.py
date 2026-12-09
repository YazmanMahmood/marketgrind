"""The Sources page: where a reader's intelligence comes from, in their words.

Not the collector (that is test_sources.py) and not the admin monitor
(test_admin.py). What is decided here: the one word each source gets, the
order those words are chosen in, and that the page puts what reached the
reader before what merely exists.
"""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

import pytest

from app.admin.stats import SILENT_SOURCE_DAYS
from app.models.content import Article
from app.models.enums import (
    AnalysisStatus,
    Category,
    Language,
    SourceMethod,
    SourceStatus,
    TranslationStatus,
)
from app.models.source import Source
from app.models.user import User
from app.users import sources

NOW = dt.datetime.now(dt.UTC)


def _source(
    source_id: int = 1,
    name: str = "Dawn",
    status: SourceStatus = SourceStatus.OK,
    enabled: bool = True,
    enabled_override: bool | None = None,
    last_success_at: dt.datetime | None = NOW,
    last_new_item_at: dt.datetime | None = NOW,
) -> Source:
    return Source(
        id=source_id, slug=name.lower(), name=name, domain=f"{name.lower()}.com",
        tier="1", tier_rank=10, category=Category.ECONOMY, language=Language.ENGLISH,
        method=SourceMethod.RSS, enabled=enabled, enabled_override=enabled_override,
        credibility=90, fetch_interval_minutes=30, timeout_seconds=30, max_retries=2,
        polite_delay_seconds=3, status=status, consecutive_failures=0,
        last_success_at=last_success_at, last_new_item_at=last_new_item_at,
    )


@pytest.fixture
def user() -> User:
    return User(id=7, email="owner@hussaintraders.pk", full_name="Imran", password_hash="x")


# -- the one word ------------------------------------------------------------


def test_a_source_producing_new_articles_is_reading() -> None:
    assert sources.state_of(_source()) == "reading"


def test_a_reachable_source_with_nothing_new_is_quiet() -> None:
    """The failure that looks healthy: 200 every time, the same ten
    articles forever. Told apart from failing so a reader does not wait
    for a fix that nobody is working on."""
    stale = NOW - dt.timedelta(days=SILENT_SOURCE_DAYS + 1)
    assert sources.state_of(_source(last_new_item_at=stale)) == "quiet"
    assert sources.state_of(_source(last_new_item_at=None)) == "quiet"


def test_the_silence_threshold_is_the_admin_monitors() -> None:
    """Two pages that disagreed about what "silent" means would send an
    operator and a reader looking at different lists."""
    just_inside = NOW - dt.timedelta(days=SILENT_SOURCE_DAYS) + dt.timedelta(minutes=1)
    assert sources.state_of(_source(last_new_item_at=just_inside), now=NOW) == "reading"


@pytest.mark.parametrize("status", [SourceStatus.BLOCKED, SourceStatus.UNSUPPORTED])
def test_a_source_that_refuses_us_or_has_no_feed_is_unreachable(status: SourceStatus) -> None:
    assert sources.state_of(_source(status=status)) == "unreachable"


def test_repeated_errors_read_as_failing() -> None:
    assert sources.state_of(_source(status=SourceStatus.FAILING)) == "failing"


def test_never_fetched_is_not_yet_read_not_quiet() -> None:
    """A new source has not gone silent; it has not started."""
    assert sources.state_of(_source(last_success_at=None, last_new_item_at=None)) == "not_yet_read"


def test_a_switched_off_source_is_off_whatever_its_history_says() -> None:
    """Its health columns describe the past. An admin's override wins over
    the file, exactly as `Source.collecting` says."""
    assert sources.state_of(_source(enabled=False)) == "off"
    assert sources.state_of(_source(enabled=True, enabled_override=False)) == "off"
    assert sources.state_of(_source(enabled=False, enabled_override=True)) == "reading"
    assert sources.state_of(_source(enabled=False, status=SourceStatus.FAILING)) == "off"


def test_every_state_the_page_can_show_is_named() -> None:
    seen = {
        sources.state_of(_source()),
        sources.state_of(_source(last_new_item_at=None)),
        sources.state_of(_source(status=SourceStatus.FAILING)),
        sources.state_of(_source(status=SourceStatus.BLOCKED)),
        sources.state_of(_source(last_success_at=None)),
        sources.state_of(_source(enabled=False)),
    }
    assert seen == set(sources.STATES)


# -- the page ----------------------------------------------------------------


def _article(article_id: int, source_id: int) -> Article:
    return Article(
        id=article_id, source_id=source_id, url=f"https://x/{article_id}",
        url_canonical=f"https://x/{article_id}", url_hash=f"h{article_id}",
        title=f"Story {article_id}", title_key=f"story {article_id}",
        published_at=NOW - dt.timedelta(hours=article_id), fetched_at=NOW,
        original_language=Language.ENGLISH, translation_status=TranslationStatus.NOT_NEEDED,
        analysis_status=AnalysisStatus.DONE, analysis_attempts=1, overridden_by_admin=False,
    )


class _Db:
    """Answers the four queries `build` makes, in the order it makes them."""

    def __init__(self, rows: list[Source], published: dict, reached: dict, latest: dict) -> None:
        self.rows = rows
        self.answers = [
            list(published.items()),
            list(reached.items()),
            [(source_id, article) for source_id, article in latest.items()],
        ]

    def scalars(self, _stmt):
        return iter(self.rows)

    def execute(self, _stmt):
        answer = self.answers.pop(0)
        return SimpleNamespace(all=lambda: answer)


def test_what_reached_the_reader_comes_before_what_merely_exists(user: User) -> None:
    """A tier-3 blog that matched twice outranks a tier-1 daily that
    matched nothing: the page is about this reader's intelligence, not
    the brief's hierarchy."""
    daily = _source(1, "Dawn")
    daily.tier, daily.tier_rank = "1", 10
    blog = _source(2, "Blog")
    blog.tier, blog.tier_rank = "3", 30
    db = _Db(
        [daily, blog],
        published={1: 200, 2: 5},
        reached={2: 2},
        latest={2: _article(9, 2)},
    )

    page = sources.build(db, user, days=90)

    assert [entry.name for entry in page.items] == ["Blog", "Dawn"]
    blog_entry, dawn_entry = page.items
    assert (blog_entry.published, blog_entry.reached) == (5, 2)
    assert (dawn_entry.published, dawn_entry.reached) == (200, 0)
    assert blog_entry.latest_title == "Story 9"
    assert dawn_entry.latest_title is None
    assert page.summary.reached_from == 1
    assert page.summary.total == 2


def test_the_search_matches_name_or_domain_and_leaves_the_summary_whole(user: User) -> None:
    rows = [_source(1, "Dawn"), _source(2, "Business Recorder")]
    rows[1].domain = "brecorder.com"
    page = sources.build(_Db(rows, {}, {}, {}), user, q="BRECORDER")

    assert [entry.name for entry in page.items] == ["Business Recorder"]
    assert page.summary.total == 2, "the summary describes the product, not the filter"


def test_the_page_carries_no_credibility_figure() -> None:
    """A number we assigned, not one we measured. Beside real counts it
    would read as a measurement."""
    from dataclasses import fields

    from app.api.v1 import schemas

    names = {f.name for f in fields(sources.Entry)} | set(schemas.SourceEntryOut.model_fields)
    assert not any("credib" in name or "score" in name for name in names)


def test_the_window_falls_back_rather_than_accepting_anything() -> None:
    assert sources.window_for(90) == 90
    assert sources.window_for(7) == sources.DEFAULT_WINDOW
    assert sources.window_for(None) == sources.DEFAULT_WINDOW

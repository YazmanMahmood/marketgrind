"""Filling a new reader's feed, instead of handing them an empty one.

`match_attempted_at` is a *global* flag. It means "this article has been
offered to everybody who existed when it was collected", which is right for a
nightly pass and wrong for somebody who signed up this morning: every article
older than their account is invisible to them, and the overview they land on
after onboarding says nothing has reached them. Which is true, and reads as
"this product is empty".

`match_for_user` asks the narrower question -- what, in the last month, would
have reached *this* reader -- against labels the model already wrote. No
network, no model call, nothing that makes somebody wait on Groq.

The invariant worth guarding above all others is in
`test_a_backfill_never_marks_an_article_as_matched_for_everyone`. If that
flag were written here, every *other* user would silently stop receiving the
article, and nothing would fail loudly enough to notice.

No database, like the rest of the suite: `load_interests` and `entities_of`
are the two queries involved and both are replaced, which leaves the decision
logic under test and nothing else.
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.alerts import matching
from app.alerts.matching import (
    BACKFILL_WINDOW,
    MATCH_WINDOW,
    UserInterests,
    match_for_user,
)
from app.models.content import Article
from app.models.enums import (
    AnalysisStatus,
    Language,
    Topic,
    TranslationStatus,
    Urgency,
)

NOW = dt.datetime.now(dt.UTC)


def article(identifier: int, *, relevant: bool = True, days_ago: int = 1) -> Article:
    return Article(
        id=identifier,
        source_id=1,
        url=f"https://example.invalid/{identifier}",
        url_canonical="c",
        url_hash=f"h{identifier}",
        title="Petrol up Rs2",
        title_key="k",
        published_at=NOW - dt.timedelta(days=days_ago),
        fetched_at=NOW - dt.timedelta(days=days_ago),
        original_language=Language.ENGLISH,
        translation_status=TranslationStatus.NOT_NEEDED,
        analysis_status=AnalysisStatus.DONE,
        analysis_attempts=1,
        topic=Topic.FUEL,
        urgency=Urgency.HIGH,
        relevant=relevant,
    )


class Reader:
    """Enough of a User for matching: an id, and nothing it reads."""

    def __init__(self, identifier: int = 7) -> None:
        self.id = identifier


class Db:
    """A session that hands back the articles it was given.

    `execute` stands in for `INSERT ... ON CONFLICT DO NOTHING RETURNING`.
    `inserted` decides whether a row comes back, which is how the real one
    tells a new match from one that already existed -- rowcount cannot, and
    that is the bug this shape exists to model.
    """

    def __init__(self, articles: list[Article], inserted: bool = True) -> None:
        self._articles = articles
        self._inserted = inserted
        self.commits = 0
        self.inserts = 0

    def scalars(self, _statement):
        return iter(self._articles)

    def execute(self, _statement):
        self.inserts += 1
        outer = self

        class Result:
            def scalar(self):
                return 1 if outer._inserted else None

        return Result()

    def commit(self):
        self.commits += 1


@pytest.fixture
def interested(monkeypatch):
    """A reader who follows fuel, against articles that are about fuel."""
    monkeypatch.setattr(
        matching,
        "load_interests",
        lambda _db, user: UserInterests(user_id=user.id, topics={Topic.FUEL.value}),
    )
    monkeypatch.setattr(
        matching, "entities_of", lambda _db, _article: (set(), set(), set(), set())
    )


# -- the invariant that protects everybody else ------------------------------


def test_a_backfill_never_marks_an_article_as_matched_for_everyone(interested) -> None:
    """The flag belongs to the global pass, and only the global pass may
    write it.

    Setting it here would tell the nightly run these articles had already
    been offered to everyone. Every other user would stop receiving them,
    silently, and the only symptom would be feeds that slowly went quiet for
    reasons nobody would trace back to a new sign-up.
    """
    articles = [article(1), article(2)]
    match_for_user(Db(articles), Reader())

    assert all(row.match_attempted_at is None for row in articles)


# -- what a new reader gets --------------------------------------------------


def test_a_new_reader_gets_the_recent_articles_their_profile_matches(
    interested,
) -> None:
    db = Db([article(1), article(2), article(3)])

    created = match_for_user(db, Reader())

    assert created == 3
    assert db.commits == 1, "one commit for the batch, not one per row"


def test_running_it_twice_creates_nothing_the_second_time(interested) -> None:
    """Idempotent, which is what lets it be called from every form that
    changes what a reader follows rather than only once at sign-up.

    It rests on the unique constraint and on RETURNING -- not on rowcount,
    which reports a row for an insert ON CONFLICT skipped and had this
    telling readers eighteen new items had arrived every time they saved.
    """
    db = Db([article(1), article(2)], inserted=False)

    assert match_for_user(db, Reader()) == 0
    assert db.inserts == 2, "it still offers each one to the database"


def test_an_article_the_model_judged_irrelevant_is_not_offered(interested) -> None:
    db = Db([article(1, relevant=False), article(2)])

    assert match_for_user(db, Reader()) == 1


def test_a_reader_who_follows_nothing_is_not_queried_at_all(monkeypatch) -> None:
    """Somebody mid-onboarding with no profile yet. Matching them would be
    work with no possible result, and the guard is the one the nightly pass
    already uses."""
    monkeypatch.setattr(
        matching, "load_interests", lambda _db, user: UserInterests(user_id=user.id)
    )
    db = Db([article(1)])

    assert match_for_user(db, Reader()) == 0
    assert db.inserts == 0
    assert db.commits == 0


def test_nothing_collected_yet_is_not_an_error(interested) -> None:
    assert match_for_user(Db([]), Reader()) == 0


# -- the window --------------------------------------------------------------


def test_a_new_reader_looks_back_further_than_the_nightly_pass() -> None:
    """Two windows, two jobs. The nightly one is about not redoing work; this
    one is about a first impression, and two days of news is not one."""
    assert BACKFILL_WINDOW > MATCH_WINDOW
    assert BACKFILL_WINDOW == dt.timedelta(days=30)

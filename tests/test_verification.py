"""The weekly check of a watched company, without fetching anybody.

Each status the check can reach, the streak that turns three unreachable
weeks into a flag, the quiet-company rule, and the promise that none of
it removes a company: a flag is a note, and the reader keeps the pen.
"""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

from app.competitors import verification as v
from app.models.enums import CompanyVerification, WatchStatus
from app.models.user import CompanyAlias, TrackedCompany

NOW = dt.datetime(2026, 12, 20, 4, 30, tzinfo=dt.UTC)


def _company(**overrides) -> TrackedCompany:
    base = dict(
        id=1, user_id=7, name="Kohinoor Mills", normalized_name="kohinoor mills",
        status=WatchStatus.CONFIRMED, enabled=True, website="https://www.kohinoormills.com/",
        unreachable_checks=0, verification_status=CompanyVerification.UNCHECKED,
    )
    base.update(overrides)
    return TrackedCompany(**base)


class FakeWeb:
    def __init__(self, status=200, text="", final_url=None, raise_=None) -> None:
        self.status, self.text, self.final_url, self.raise_ = status, text, final_url, raise_
        self.asked: list[str] = []

    def get(self, url, **kwargs):
        self.asked.append(url)
        if self.raise_:
            raise self.raise_
        return SimpleNamespace(
            ok=self.status == 200, status=self.status, url=self.final_url or url,
            text=self.text, error=None if self.status else "connection refused",
        )


# -- each status ------------------------------------------------------------------------


def test_a_site_that_answers_and_names_the_company_is_ok() -> None:
    found = v.check(_company(), FakeWeb(text="<title>Kohinoor Mills Limited</title>"))
    assert found.status is CompanyVerification.OK


def test_an_alias_on_the_page_counts_as_the_name() -> None:
    company = _company()
    company.aliases = [CompanyAlias(alias="KML", normalized_alias="kml")]
    found = v.check(company, FakeWeb(text="<body>Welcome to KML, weavers since 1953</body>"))
    assert found.status is CompanyVerification.OK


def test_a_site_that_answers_without_the_name_is_name_missing() -> None:
    found = v.check(_company(), FakeWeb(text="<title>Domain for sale</title>"))
    assert found.status is CompanyVerification.NAME_MISSING
    assert "no longer names" in found.note


def test_a_site_that_redirects_to_another_host_has_moved() -> None:
    web = FakeWeb(text="<title>Kohinoor Mills</title>", final_url="https://www.kohinoorgroup.com/mills")
    found = v.check(_company(), web)
    assert found.status is CompanyVerification.MOVED
    assert found.note == "the site now redirects to kohinoorgroup.com"
    assert found.final_url == "https://www.kohinoorgroup.com/mills"


def test_www_is_not_a_move() -> None:
    web = FakeWeb(text="<title>Kohinoor Mills</title>", final_url="https://kohinoormills.com/")
    assert v.check(_company(), web).status is CompanyVerification.OK


def test_a_site_that_does_not_answer_is_unreachable() -> None:
    assert v.check(_company(), FakeWeb(status=503)).status is CompanyVerification.UNREACHABLE
    assert v.check(_company(), FakeWeb(status=None)).status is CompanyVerification.UNREACHABLE
    failed = v.check(_company(), FakeWeb(raise_=ConnectionError("boom")))
    assert failed.status is CompanyVerification.UNREACHABLE and "ConnectionError" in failed.note


def test_a_company_with_no_website_is_left_unchecked() -> None:
    web = FakeWeb()
    found = v.check(_company(website=None), web)
    assert found.status is CompanyVerification.UNCHECKED and web.asked == []


# -- recording, and the streak ------------------------------------------------------------


def test_unreachable_checks_add_up_and_any_answer_resets_them() -> None:
    company = _company()
    for n in (1, 2, 3):
        v.record(company, v.Check(CompanyVerification.UNREACHABLE, note="503"), NOW)
        assert company.unreachable_checks == n
    assert company.verification_status is CompanyVerification.UNREACHABLE
    assert company.last_verified_at == NOW
    assert company.verification_note == "503"

    v.record(company, v.Check(CompanyVerification.NAME_MISSING, note="x"), NOW)
    assert company.unreachable_checks == 0, "a site that answered, even wrongly, has not gone"
    assert company.verification_status is CompanyVerification.NAME_MISSING

    v.record(company, v.Check(CompanyVerification.OK), NOW)
    assert company.verification_note is None


def test_an_unchecked_result_does_not_touch_the_streak() -> None:
    company = _company(unreachable_checks=2)
    v.record(company, v.Check(CompanyVerification.UNCHECKED, note="no website recorded"), NOW)
    assert company.unreachable_checks == 2


# -- flags ----------------------------------------------------------------------------------


def test_three_unreachable_weeks_are_flagged_and_two_are_not() -> None:
    assert v.flags(_company(unreachable_checks=2, last_mentioned_at=NOW), NOW) == []
    assert v.flags(_company(unreachable_checks=3, last_mentioned_at=NOW), NOW) == [
        "website unreachable for 3 weekly checks"
    ]


def test_a_moved_or_renamed_site_is_said_in_words() -> None:
    moved = _company(
        verification_status=CompanyVerification.MOVED,
        verification_note="the site now redirects to kohinoorgroup.com", last_mentioned_at=NOW,
    )
    assert v.flags(moved, NOW) == ["the site now redirects to kohinoorgroup.com"]
    renamed = _company(verification_status=CompanyVerification.NAME_MISSING, last_mentioned_at=NOW)
    assert v.flags(renamed, NOW) == ["website no longer names the company"]


def test_half_a_year_without_a_mention_is_flagged() -> None:
    quiet = _company(last_mentioned_at=NOW - dt.timedelta(days=200))
    assert v.flags(quiet, NOW) == ["no news mention for 200 days"]
    recent = _company(last_mentioned_at=NOW - dt.timedelta(days=179))
    assert v.flags(recent, NOW) == []


def test_a_company_never_mentioned_is_quiet_only_once_it_has_had_time() -> None:
    fresh = _company(last_mentioned_at=None, decided_at=NOW - dt.timedelta(days=10))
    assert v.flags(fresh, NOW) == []
    old = _company(last_mentioned_at=None, decided_at=NOW - dt.timedelta(days=181))
    assert v.flags(old, NOW) == ["no news mention since it was added, 181 days ago"]


def test_a_flag_never_changes_what_is_watched() -> None:
    company = _company(unreachable_checks=5, last_mentioned_at=NOW - dt.timedelta(days=400))
    v.record(company, v.Check(CompanyVerification.UNREACHABLE), NOW)
    assert len(v.flags(company, NOW)) == 2
    assert company.status is WatchStatus.CONFIRMED and company.enabled is True


# -- last mention ----------------------------------------------------------------------------


class _MentionDb:
    def __init__(self, rows) -> None:
        self.rows = rows

    def execute(self, _stmt):
        return SimpleNamespace(all=lambda: self.rows)


def test_the_last_mention_is_the_newest_article_naming_the_company_or_an_alias() -> None:
    company = _company(last_mentioned_at=None)
    company.aliases = [CompanyAlias(alias="KML", normalized_alias="kml")]
    other = _company(id=2, name="Sapphire", normalized_name="sapphire", last_mentioned_at=NOW)
    db = _MentionDb([
        ("kohinoor mills", NOW - dt.timedelta(days=30)),
        ("kml", NOW - dt.timedelta(days=3)),
        ("sapphire", NOW),
    ])

    changed = v.refresh_mentions(db, [company, other])

    assert changed == 1, "Sapphire's date was already right"
    assert company.last_mentioned_at == NOW - dt.timedelta(days=3), "the alias was newer"


def test_the_weekly_job_is_on_the_schedule() -> None:
    from app import worker

    scheduler = worker.build_scheduler()
    job = next(j for j in scheduler.get_jobs() if j.id == "verify_companies")
    assert "sun" in str(job.trigger).lower()

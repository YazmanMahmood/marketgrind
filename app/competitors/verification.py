"""Checking, once a week, that a watched company is still where we left it.

A watchlist ages. A site goes dark, a company is bought and its domain
redirects to the buyer, a page is rebuilt and no longer says the name, or
a rival simply stops being in the news. None of that should quietly
remove a company a reader chose to watch -- but all of it should be said
on the page, so the reader can decide.

So, weekly, for every confirmed company with a website:

  - fetch the site, politely, as the search path did when it first
    proved it (`app/competitors/search.py`);
  - `OK` when it answers and names the company (or an alias);
  - `MOVED` when it answers from a different host than the one stored;
  - `NAME_MISSING` when it answers and does not name the company;
  - `UNREACHABLE` when it does not answer at all.

And for every confirmed company, with or without a site, the date of the
last article in our corpus that named it, from `article_companies`.

Flags are derived, not stored: three consecutive unreachable checks, or no
mention for 180 days. `flags()` is a pure function of the row so the page,
the API and the tests all read the same rule. Nothing here changes a
company's status or its `enabled`; a flag is a note, and the reader keeps
the pen.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.logging import get_logger
from app.models.content import Article, ArticleCompany
from app.models.enums import CompanyVerification, WatchStatus
from app.models.user import TrackedCompany

log = get_logger("competitors")

#: Unreachable this many checks in a row before the page says so. Three
#: weeks: one is a bad night, two is a bad fortnight, three is a site that
#: has gone.
UNREACHABLE_STREAK = 3
#: No article naming the company for this long before the page says so.
SILENT_DAYS = 180


@dataclass(frozen=True)
class Check:
    """What one fetch of a company's site found."""

    status: CompanyVerification
    note: str = ""
    final_url: str = ""


@dataclass
class Stats:
    checked: int = 0
    ok: int = 0
    moved: int = 0
    unreachable: int = 0
    name_missing: int = 0
    mentions_updated: int = 0
    skipped: list[str] = field(default_factory=list)

    def summary_line(self) -> str:
        return (
            f"{self.checked} checked: {self.ok} ok, {self.moved} moved, "
            f"{self.unreachable} unreachable, {self.name_missing} not naming the company; "
            f"{self.mentions_updated} mention dates updated"
        )


def _host(url: str) -> str:
    return (urlsplit(url).netloc or "").lower().removeprefix("www.")


def names_of(company: TrackedCompany) -> list[str]:
    return [company.name, *(alias.alias for alias in getattr(company, "aliases", []) or [])]


def check(company: TrackedCompany, web) -> Check:
    """Fetch the company's site and say what was found. Never raises."""
    from app.competitors.search import name_in_text, page_title_and_text

    url = (company.website or "").strip()
    if not url:
        return Check(CompanyVerification.UNCHECKED, note="no website recorded")
    try:
        result = web.get(url, max_retries=1)
    except Exception as exc:  # noqa: BLE001 -- a stranger's server; never raise
        return Check(CompanyVerification.UNREACHABLE, note=f"fetch failed: {type(exc).__name__}")
    status = getattr(result, "status", None)
    if not getattr(result, "ok", False) or status != 200:
        return Check(
            CompanyVerification.UNREACHABLE,
            note=f"the site answered {status}" if status else (getattr(result, "error", None) or "no answer"),
        )
    final_url = getattr(result, "url", url) or url
    if _host(final_url) and _host(final_url) != _host(url):
        return Check(
            CompanyVerification.MOVED,
            note=f"the site now redirects to {_host(final_url)}",
            final_url=final_url,
        )
    title, text = page_title_and_text(getattr(result, "text", "") or "")
    for name in names_of(company):
        if name and (name_in_text(name, title) or name_in_text(name, text)):
            return Check(CompanyVerification.OK, final_url=final_url)
    return Check(
        CompanyVerification.NAME_MISSING,
        note="the site answers but its page no longer names the company",
        final_url=final_url,
    )


def record(company: TrackedCompany, found: Check, now: dt.datetime | None = None) -> None:
    """Write one check onto the row. The streak counts consecutive
    unreachable checks and resets on anything else -- a site that answered,
    even with the wrong name, is not a site that has gone."""
    now = now or dt.datetime.now(dt.UTC)
    company.last_verified_at = now
    company.verification_status = found.status
    company.verification_note = (found.note or None) and found.note[:300]
    if found.status is CompanyVerification.UNREACHABLE:
        company.unreachable_checks = int(company.unreachable_checks or 0) + 1
    elif found.status is not CompanyVerification.UNCHECKED:
        company.unreachable_checks = 0


def flags(company: TrackedCompany, now: dt.datetime | None = None) -> list[str]:
    """What the page should say about this company, if anything.

    Derived from the row every time rather than stored, so the two notes
    cannot drift from the facts behind them. A company confirmed less than
    180 days ago with no mention yet is not "silent": it has not had time.
    """
    now = now or dt.datetime.now(dt.UTC)
    out: list[str] = []
    streak = int(getattr(company, "unreachable_checks", 0) or 0)
    if streak >= UNREACHABLE_STREAK:
        out.append(f"website unreachable for {streak} weekly checks")
    status = getattr(company, "verification_status", None)
    if status is CompanyVerification.MOVED:
        out.append(getattr(company, "verification_note", None) or "website has moved")
    elif status is CompanyVerification.NAME_MISSING:
        out.append("website no longer names the company")

    last = getattr(company, "last_mentioned_at", None)
    since = last or getattr(company, "decided_at", None) or getattr(company, "created_at", None)
    if since is not None:
        if since.tzinfo is None:
            since = since.replace(tzinfo=dt.UTC)
        quiet = (now - since).days
        if quiet >= SILENT_DAYS:
            out.append(
                f"no news mention for {quiet} days"
                if last is not None
                else f"no news mention since it was added, {quiet} days ago"
            )
    return out


def refresh_mentions(db: Session, companies: list[TrackedCompany]) -> int:
    """`last_mentioned_at` from the corpus: the newest article naming the
    company or an alias, by published date, or by fetch date where the
    publisher gave none. Global, not per reader -- a mention is a mention.
    Returns how many rows changed."""
    if not companies:
        return 0
    wanted: dict[str, list[TrackedCompany]] = {}
    for company in companies:
        for key in {company.normalized_name, *(a.normalized_alias for a in getattr(company, "aliases", []) or [])}:
            if key:
                wanted.setdefault(key, []).append(company)
    if not wanted:
        return 0
    when = func.max(func.coalesce(Article.published_at, Article.fetched_at))
    rows = db.execute(
        select(ArticleCompany.normalized_name, when)
        .join(Article, Article.id == ArticleCompany.article_id)
        .where(ArticleCompany.normalized_name.in_(list(wanted)))
        .group_by(ArticleCompany.normalized_name)
    ).all()
    latest: dict[int, dt.datetime] = {}
    for key, seen in rows:
        if seen is None:
            continue
        for company in wanted.get(key, []):
            if company.id not in latest or seen > latest[company.id]:
                latest[company.id] = seen
    changed = 0
    for company in companies:
        seen = latest.get(company.id)
        if seen is not None and seen != company.last_mentioned_at:
            company.last_mentioned_at = seen
            changed += 1
    return changed


def run(db: Session, web=None, limit: int = 300) -> Stats:
    """The weekly pass. One company's failure is its own."""
    stats = Stats()
    companies = list(
        db.scalars(
            select(TrackedCompany)
            .where(TrackedCompany.status == WatchStatus.CONFIRMED, TrackedCompany.enabled.is_(True))
            .order_by(TrackedCompany.last_verified_at.asc().nullsfirst(), TrackedCompany.id)
            .limit(limit)
        )
    )
    stats.mentions_updated = refresh_mentions(db, companies)
    db.commit()

    if web is None:
        from app.sources.http import PoliteClient

        web = PoliteClient()
        own = True
    else:
        own = False
    try:
        for company in companies:
            if not company.website:
                stats.skipped.append(f"{company.name}: no website")
                continue
            try:
                found = check(company, web)
                record(company, found)
                stats.checked += 1
                counter = {
                    CompanyVerification.OK: "ok",
                    CompanyVerification.MOVED: "moved",
                    CompanyVerification.UNREACHABLE: "unreachable",
                    CompanyVerification.NAME_MISSING: "name_missing",
                }.get(found.status)
                if counter:
                    setattr(stats, counter, getattr(stats, counter) + 1)
                db.commit()
            except Exception as exc:  # noqa: BLE001 -- one company must not end the pass
                db.rollback()
                stats.skipped.append(f"{company.name}: {type(exc).__name__}: {exc}"[:200])
    finally:
        if own:
            web.close()
    log.info("company verification finished", extra={"result": stats.summary_line()})
    return stats

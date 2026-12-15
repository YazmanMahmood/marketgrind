"""What watched companies were reported to have done.

Every row this module writes has an article behind it and the sentence it was
read from. That is not a convention we are keeping to: `article_id` is NOT
NULL and the evidence is what the interface prints under the claim, so a
development with no source cannot be stored at all.

The model's job here is narrow and worth stating, because the temptation is to
widen it. It reads one article that names one company and answers: *what did
this article say this company did?* It is not asked whether the company is
doing well, how it compares with the reader, what its strategy is, or what it
might do next. Those are the questions a model answers from training data when
the evidence runs out, and the answers are indistinguishable from the real
ones on the page.

Where the article says nothing, the answer is nothing. `extract` returning an
empty list for an article that merely mentions a company in passing is the
normal case, not a failure.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.analysis.charter import system_prompt
from app.analysis.groq_client import GroqClient, GroqNotConfigured
from app.logging import get_logger
from app.models.content import Article, ArticleCompany, ArticleContent
from app.models.enums import DevelopmentKind, LlmPurpose, Verification, WatchStatus
from app.models.user import CompanyArticleRead, CompanyDevelopment, TrackedCompany, User

log = get_logger("competitors")

#: How much of an article the model sees. The same budget as analysis: the
#: facts in a news report are in the opening paragraphs.
MAX_BODY_CHARS = 6000

MAX_TOKENS = 1800

TASK = """Your task: report what the article says the named company did.

Rules for this task specifically:
- Report only actions the article states. If it merely mentions the company \
in passing, in a list, or as background, return an empty list.
- "evidence" must be a sentence copied verbatim from the article. If you \
cannot copy a sentence that supports the development, do not report it.
- "headline" is your own one-line summary, under 120 characters. Never the \
publication's own words.
- Include "amount" only if the article prints a figure, with its unit exactly \
as written. Never convert, total or estimate one.
- Set "verification" to "reported" when the article says it plainly. Use \
"assessed" when you are reading it from what the article says rather than \
repeating it, and keep those to a minimum.
- Do not report the company's size, market share, revenue or valuation unless \
the article prints the figure.

kind must be one of: project | expansion | product | pricing | hiring | \
partnership | financial | regulatory | other

Return JSON exactly:
{"developments": [{"kind": "...", "headline": "...", "evidence": "...", \
"location": "...", "amount": null, "amount_unit": null, \
"verification": "reported|assessed"}]}"""


@dataclass
class Development:
    """One reported action, before it is written down."""

    kind: DevelopmentKind
    headline: str
    evidence: str
    location: str = ""
    amount: float | None = None
    amount_unit: str = ""
    verification: Verification = Verification.REPORTED


def _normalise(text: str) -> str:
    """For comparing a quoted sentence with the article it should be in."""
    return " ".join((text or "").lower().split())


def parse(payload: dict | None, body: str | None) -> list[Development]:
    """Validate a reply, and drop anything the article does not support.

    The evidence check is the point. A development whose quoted sentence is
    not in the article is a development the model composed, and it is dropped
    here rather than stored and shown with a source link that does not say it.
    This is the same guarantee `app/analysis/verify.py` gives for figures,
    applied to claims about companies.
    """
    if not isinstance(payload, dict):
        return []

    haystack = _normalise(body or "")
    out: list[Development] = []

    for raw in payload.get("developments") or []:
        if not isinstance(raw, dict):
            continue

        headline = str(raw.get("headline") or "").strip()
        evidence = str(raw.get("evidence") or "").strip()
        if len(headline) < 8 or len(evidence) < 20:
            continue

        # The sentence has to actually be in the article. Compared on a
        # normalised form, because the model reproduces spacing and quote
        # marks loosely and a strict match would discard honest evidence.
        if haystack and _normalise(evidence) not in haystack:
            log.info(
                "development dropped: evidence not in the article",
                extra={"headline": headline[:80]},
            )
            continue

        try:
            kind = DevelopmentKind(str(raw.get("kind") or "other").strip().lower())
        except ValueError:
            kind = DevelopmentKind.OTHER

        try:
            verification = Verification(
                str(raw.get("verification") or "reported").strip().lower()
            )
        except ValueError:
            verification = Verification.REPORTED

        amount = raw.get("amount")
        try:
            amount = float(amount) if amount is not None else None
        except (TypeError, ValueError):
            amount = None

        out.append(
            Development(
                kind=kind,
                headline=headline[:300],
                evidence=evidence[:2000],
                location=str(raw.get("location") or "").strip()[:120],
                amount=amount,
                amount_unit=str(raw.get("amount_unit") or "").strip()[:40],
                verification=verification,
            )
        )
    return out


def extract(
    db: Session,
    company: TrackedCompany,
    article: Article,
    body: str | None,
    client: GroqClient | None = None,
) -> list[Development] | None:
    """Ask what this article says this company did. Stores nothing.

    None when the model did not answer; a list, often empty, when it did.
    The caller needs the difference: an article the model read and found
    nothing in is finished with, and an article the model never saw is not.

    Routed through `app.analysis.llm` but deliberately **not** a deep task,
    and the distinction is the whole of §8. Reading a development out of a
    story is structured extraction from evidence already in front of the
    model, which is the work Groq is assigned, and it runs once per company
    per article -- the batch path makes dozens in a pass. Judging whether
    that company is a competitor at all is the reasoning, and that one goes
    to Gemini.

    It routes anyway so every call in the product is logged, paced and
    costed through one layer, rather than this one going around it.
    """
    from app.analysis import llm

    system = system_prompt(TASK)
    prompt = (
        f"Company: {company.name}\n"
        f"Publication: {article.source.name if article.source else 'unknown'}\n"
        f"Headline: {article.display_title}\n\n"
        f"Article:\n{(body or '')[:MAX_BODY_CHARS]}"
    )
    if client is not None:
        result = client.complete(
            system=system, user=prompt,
            purpose=LlmPurpose.ANALYSIS, max_tokens=MAX_TOKENS,
        )
    else:
        result = llm.complete(
            "competitor_development",
            system=system, user=prompt,
            purpose=LlmPurpose.ANALYSIS, max_tokens=MAX_TOKENS,
        )
    db.add_all(result.log_rows(article_id=article.id))

    if not result.ok:
        return None
    return parse(result.data, body)


def store(
    db: Session, company: TrackedCompany, article: Article, developments: list[Development]
) -> int:
    """Write developments, one per company per article per kind.

    The unique constraint is what makes a second pass over the same article
    safe: re-running analysis must not double somebody's timeline.
    """
    from sqlalchemy.dialects.postgresql import insert

    when = (article.published_at or article.fetched_at)
    occurred = when.date() if when else None

    written = 0
    for development in developments:
        # RETURNING rather than rowcount. On an INSERT ... ON CONFLICT DO
        # NOTHING the driver may report -1 for "unknown", which quietly turned
        # three stored developments into a reported count of minus three.
        # Counting the rows that actually came back cannot be ambiguous.
        stored = db.execute(
            insert(CompanyDevelopment)
            .values(
                tracked_company_id=company.id,
                article_id=article.id,
                kind=development.kind,
                verification=development.verification,
                headline=development.headline,
                evidence=development.evidence or None,
                location=development.location or None,
                occurred_on=occurred,
                amount=development.amount,
                amount_unit=development.amount_unit or None,
            )
            .on_conflict_do_nothing(constraint="uq_development_scope")
            .returning(CompanyDevelopment.id)
        ).all()
        written += len(stored)
    return written


def already_read(db: Session, company: TrackedCompany, article: Article) -> bool:
    """Has a pass already read this article for this company?

    Two tables answer. `company_article_reads` is the record kept for the
    purpose; `company_developments` is consulted as well because articles
    read before that table existed left a row there and nowhere else, and
    re-reading every one of them would be a day of model calls for nothing.
    """
    read = db.scalar(
        select(CompanyArticleRead.article_id).where(
            CompanyArticleRead.tracked_company_id == company.id,
            CompanyArticleRead.article_id == article.id,
        )
    )
    if read is not None:
        return True
    existing = db.scalars(
        select(CompanyDevelopment).where(
            CompanyDevelopment.tracked_company_id == company.id,
            CompanyDevelopment.article_id == article.id,
        )
    ).first()
    return existing is not None


def mark_read(db: Session, company: TrackedCompany, article: Article) -> None:
    """Remember that the model has answered for this pair.

    Written whether or not anything came of it: "nothing here" is an
    answer, and the whole point of the table is not to buy it twice.
    """
    from sqlalchemy.dialects.postgresql import insert

    db.execute(
        insert(CompanyArticleRead)
        .values(
            tracked_company_id=company.id,
            article_id=article.id,
            read_at=dt.datetime.now(dt.UTC),
        )
        .on_conflict_do_nothing(index_elements=["tracked_company_id", "article_id"])
    )


def watched_companies(db: Session, user_id: int | None = None) -> list[TrackedCompany]:
    """Companies somebody actually watches.

    Suggestions are excluded. A name the model proposed and nobody has agreed
    to must not start accumulating a timeline -- that would be the product
    asserting the thing it is asking about.
    """
    query = select(TrackedCompany).where(
        TrackedCompany.status == WatchStatus.CONFIRMED,
        TrackedCompany.enabled.is_(True),
    )
    if user_id is not None:
        query = query.where(TrackedCompany.user_id == user_id)
    return list(db.scalars(query))


def run_extraction(db: Session, limit: int = 25) -> int:
    """Find articles that name a watched company and read what they say it did.

    Only articles with a body: a headline naming a company says it was in the
    news, not what it did, and asking the model to expand one into a
    development is asking it to make something up.
    """
    from app.models.content import ArticleCompany
    from app.models.enums import ExtractionStatus

    companies = watched_companies(db)
    if not companies:
        return 0

    by_name: dict[str, list[TrackedCompany]] = {}
    for company in companies:
        by_name.setdefault(company.normalized_name, []).append(company)
        for alias in company.aliases:
            by_name.setdefault(alias.normalized_alias, []).append(company)

    rows = db.execute(
        select(Article, ArticleCompany.normalized_name, ArticleContent.body)
        .join(ArticleCompany, ArticleCompany.article_id == Article.id)
        .join(ArticleContent, ArticleContent.article_id == Article.id)
        .where(
            ArticleCompany.normalized_name.in_(list(by_name)),
            Article.body_status == ExtractionStatus.DONE,
        )
        .order_by(desc(Article.published_at))
        .limit(limit * 3)
    ).all()

    # No client built here. `extract` routes each call itself, and the pace
    # gate is process-wide, so a shared instance bought nothing except a
    # second place deciding which provider answers.
    written = 0
    seen: set[tuple[int, int]] = set()

    for article, name, body in rows:
        for company in by_name.get(name, []):
            key = (company.id, article.id)
            if key in seen:
                continue
            seen.add(key)

            # Already read, with or without a development to show for it.
            # An article that named the company and said nothing used to look
            # unread on every pass, and went back to the model every fifteen
            # minutes; `mark_read` below is what stops that.
            if already_read(db, company, article):
                continue

            developments = extract(db, company, article, body)
            if developments is None:
                # The model did not answer. The article is left unread so the
                # next pass tries again; only the failed call's log rows are
                # kept.
                db.commit()
                continue

            written += store(db, company, article, developments)
            mark_read(db, company, article)
            db.commit()
            if len(seen) >= limit:
                log.info("development extraction finished", extra={"written": written})
                return written

    log.info("development extraction finished", extra={"written": written})
    return written


def for_company(db: Session, company: TrackedCompany, limit: int = 30) -> list:
    """One company's timeline: developments newest first, with their article."""
    return list(
        db.execute(
            select(CompanyDevelopment, Article)
            .join(Article, Article.id == CompanyDevelopment.article_id)
            .where(CompanyDevelopment.tracked_company_id == company.id)
            .order_by(
                desc(CompanyDevelopment.occurred_on), desc(CompanyDevelopment.id)
            )
            .limit(limit)
        ).all()
    )


#: How far back the competitor page looks by default.
#:
#: Three months rather than one. A competitor's moves are not news in the way
#: a fuel revision is -- a plant announced in September still shapes what
#: they are doing in December, and a month-long window on a watchlist of six
#: companies shows an empty page far more often than it shows anything. The
#: reader can narrow it; they could not widen it.
DEFAULT_WINDOW_DAYS = 90

#: Offered on the page. Bounded rather than free, because these go into a
#: date comparison and "?days=99999999" is a table scan somebody typed by
#: accident.
WINDOW_CHOICES = (7, 30, 90, 180, 365)


def window_for(days: int | None) -> int:
    """The window to read, from whatever arrived in the query string.

    Clamped to the offered choices rather than taken literally: `days` ends
    up in a date comparison, and an arbitrary number is a table scan somebody
    typed by accident. An unrecognised value falls back to the default rather
    than raising -- a stale bookmark should show a page, not a 422.
    """
    return days if days in WINDOW_CHOICES else DEFAULT_WINDOW_DAYS


def recent_for_user(
    db: Session,
    user: User,
    days: int = DEFAULT_WINDOW_DAYS,
    limit: int = 50,
    oldest_first: bool = False,
) -> list:
    """Everything the companies this user watches were reported to have done.

    `oldest_first` reverses the order rather than reading a different set.
    Someone catching up on a competitor they have just started watching wants
    to read forwards; someone checking what happened this week wants the
    newest. Both are the same query.
    """
    since = dt.datetime.now(dt.UTC).date() - dt.timedelta(days=days)
    direction = (
        (CompanyDevelopment.occurred_on.asc(), CompanyDevelopment.id.asc())
        if oldest_first
        else (desc(CompanyDevelopment.occurred_on), desc(CompanyDevelopment.id))
    )
    return list(
        db.execute(
            select(CompanyDevelopment, TrackedCompany, Article)
            .join(TrackedCompany, TrackedCompany.id == CompanyDevelopment.tracked_company_id)
            .join(Article, Article.id == CompanyDevelopment.article_id)
            .where(
                TrackedCompany.user_id == user.id,
                TrackedCompany.status == WatchStatus.CONFIRMED,
                CompanyDevelopment.occurred_on >= since,
            )
            .order_by(*direction)
            .limit(limit)
        ).all()
    )


def why_nothing_yet(db: Session, user: User, days: int) -> str:
    """Why the timeline is empty, when it is.

    Four states look identical from a blank panel and only one of them is
    anybody's to act on:

      nothing watched        they have not confirmed a competitor
      nothing collected      we hold no article that names any of them
      named, not read        an article names them but nothing has been
                             extracted from it yet
      read, nothing to say   we looked and they did nothing in this window

    The third and fourth are the ones that get mistaken for a bug. The second
    is the common one for a sector we do not collect much of, and saying so
    is the difference between "this product is broken" and "this product has
    not been pointed at the right newspapers yet".
    """
    confirmed = list(
        db.scalars(
            select(TrackedCompany).where(
                TrackedCompany.user_id == user.id,
                TrackedCompany.status == WatchStatus.CONFIRMED,
            )
        )
    )
    if not confirmed:
        return (
            "No competitors are being watched yet. Confirm one and anything "
            "we have collected about them appears here."
        )

    # Against `normalized_name`, which is what the watchlist is matched on.
    # This compared `lower(name)` with normalised names, which differ for any
    # name with punctuation or a suffix, so a reader with a hundred articles
    # naming their competitor was told we had collected nothing about them.
    names = sorted(row.normalized_name for row in confirmed if row.normalized_name)
    named = db.scalar(
        select(func.count(ArticleCompany.id)).where(
            ArticleCompany.normalized_name.in_(names)
        )
    ) or 0

    if not named:
        return (
            f"Nothing we have collected names {_listed(confirmed)}. That is "
            "about which newspapers we read rather than about them -- they "
            "may well be busy, and we would not know."
        )

    return (
        f"{named} article(s) name them, but nothing has been read out of "
        f"those yet, or nothing happened in the last {days} days."
    )


def _listed(companies: list) -> str:
    """The watched names, as a reader would say them."""
    names = [row.name for row in companies[:3]]
    rest = len(companies) - len(names)
    joined = ", ".join(names)
    return f"{joined} or {rest} other(s)" if rest > 0 else joined


def refresh(db: Session, limit: int = 25) -> int:
    """The worker's entry point. A missing key is not a job failure."""
    try:
        return run_extraction(db, limit=limit)
    except GroqNotConfigured:
        # A warning, not information: a deployment with no key reads no
        # competitor news at all, and the job reporting success hid that.
        log.warning("development extraction skipped: no API key")
        return 0


@dataclass
class CompanyRow:
    """One company as the comparison table shows it.

    Counts only. There is no revenue, market share or pricing field here
    because there is no evidence for one, and a column invites a value.
    """

    company: TrackedCompany
    mentions: int = 0
    developments: int = 0
    latest: CompanyDevelopment | None = None


def summary_rows(db: Session, user: User) -> list[CompanyRow]:
    """The watchlist with what we can actually count beside each name.

    Mentions are counted here rather than read from
    `tracked_companies.mention_count`. That column is written by nothing --
    it was added in Phase 1 as a cache and no code ever maintained it -- so
    every row showed zero mentions however often a company appeared. A number
    on a page that is always zero is worse than no number: it reads as "this
    company is never in the news" rather than "we are not counting".

    Counted through Match, so a user is never told about a mention in an
    article they were not shown.
    """
    from sqlalchemy import func

    from app.models.content import ArticleCompany
    from app.models.matching import Match

    companies = list(
        db.scalars(
            select(TrackedCompany)
            .where(
                TrackedCompany.user_id == user.id,
                TrackedCompany.status == WatchStatus.CONFIRMED,
            )
            .order_by(TrackedCompany.name)
        )
    )
    if not companies:
        return []

    ids = [company.id for company in companies]
    counts = dict(
        db.execute(
            select(
                CompanyDevelopment.tracked_company_id, func.count(CompanyDevelopment.id)
            )
            .where(CompanyDevelopment.tracked_company_id.in_(ids))
            .group_by(CompanyDevelopment.tracked_company_id)
        ).all()
    )

    latest: dict[int, CompanyDevelopment] = {}
    for row in db.scalars(
        select(CompanyDevelopment)
        .where(CompanyDevelopment.tracked_company_id.in_(ids))
        .order_by(desc(CompanyDevelopment.occurred_on), desc(CompanyDevelopment.id))
    ):
        latest.setdefault(row.tracked_company_id, row)

    mentions = dict(
        db.execute(
            select(ArticleCompany.normalized_name, func.count(ArticleCompany.id))
            .join(Match, Match.article_id == ArticleCompany.article_id)
            .where(Match.user_id == user.id)
            .group_by(ArticleCompany.normalized_name)
        ).all()
    )

    return [
        CompanyRow(
            company=company,
            mentions=mentions.get(company.normalized_name, 0),
            developments=counts.get(company.id, 0),
            latest=latest.get(company.id),
        )
        for company in companies
    ]

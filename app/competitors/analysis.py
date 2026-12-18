"""A competitive brief, written over the evidence we hold and nothing else.

The competitors page lists what each watched company did, one line at a
time, with the sentence it came from. This module reads that list as a
whole -- developments from articles, findings from the companies' own
posts, notices from their own websites -- numbers every item, and asks
Gemini to write what it adds up to: a summary per company, the moves that
matter, how much pressure each puts on the reader's business, and what
cannot be told from what we hold.

The rule that makes this honest is the one every brief here follows:
**a claim with no valid citation is not a claim, it is a gap.** The model
is handed numbered evidence and must cite numbers; a move that cites
nothing we hold is dropped into the gaps list, and a pressure rating with
no cited move behind it is discarded. What survives is checkable, because
every number links to the article, post or notice it came from.

Cached per reader, window and set of evidence for a fortnight, through
`llm.cached`. The page reads the matrix and the evidence on every load and
the brief only when it has been written; writing it is a POST, because it
spends money.
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis import llm
from app.analysis.charter import system_prompt
from app.competitors import notices as notices_module
from app.competitors import timeline
from app.logging import get_logger
from app.models.enums import LlmPurpose, WatchStatus
from app.models.user import TrackedCompany, User
from app.social import analyse as social_analyse

log = get_logger("competitors")

TASK = "competitive_analysis"
WINDOW_CHOICES = (30, 90, 180, 365)
DEFAULT_WINDOW = 90
MAX_ITEMS = 60
MAX_TOKENS = 2600
PRESSURES = ("low", "medium", "high")

INSTRUCTIONS = """Your task: write a short competitive brief for the business described above, \
from the numbered evidence below and NOTHING else.

The evidence is everything we hold about the companies this business watches: \
what articles reported they did, what they announced on their own channels, and \
notices on their own websites. Each item has a number.

Rules:
- Every "move" must cite the numbers it rests on in "refs". A move you cannot \
cite, do not write. If a company has no evidence, say so in its summary and give \
it no moves and no pressure.
- "pressure" is how much this company's recent activity presses on the reader's \
business: "low", "medium" or "high", with "why" citing numbers. Give it only when \
there is at least one cited move.
- Do not estimate size, revenue, market share or growth. Do not infer a trend \
from one item. Do not use the companies' own marketing wording.
- "gaps" are what a reader would want to know that this evidence cannot tell \
them. Be specific.
- "overall" is two plain sentences across all companies.

Return JSON exactly:
{"companies": [{"name": "...", "summary": "...", "moves": [{"text": "...", \
"refs": [1, 2]}], "pressure": "low|medium|high", "why": "..."}], \
"overall": "...", "gaps": ["..."]}"""


@dataclass
class Item:
    """One piece of evidence, numbered for the model and linked for the reader."""

    index: int
    company_id: int
    company: str
    source: str  # article | post | notice
    kind: str
    headline: str
    evidence: str | None
    occurred_on: dt.date | None
    url: str
    verification: str  # reported | assessed | own words


@dataclass
class Row:
    """One watched company in the matrix."""

    company_id: int
    name: str
    relationship: str
    scale: str
    mentions: int = 0
    developments: int = 0
    findings: int = 0
    notices: int = 0
    kinds: dict[str, int] = field(default_factory=dict)
    latest: dt.date | None = None


@dataclass
class Move:
    text: str
    refs: list[int]


@dataclass
class Brief:
    company_id: int | None
    name: str
    summary: str
    moves: list[Move] = field(default_factory=list)
    pressure: str | None = None
    why: str = ""


@dataclass
class Analysis:
    window_days: int
    rows: list[Row]
    items: list[Item]
    briefs: list[Brief] = field(default_factory=list)
    overall: str = ""
    gaps: list[str] = field(default_factory=list)
    written: bool = False
    model_available: bool = False
    limitation: str = ""


def window_for(days: int | None) -> int:
    return days if days in WINDOW_CHOICES else DEFAULT_WINDOW


# -- the evidence --------------------------------------------------------------


def gather(db: Session, user: User, days: int = DEFAULT_WINDOW) -> tuple[list[Row], list[Item]]:
    """The matrix and the numbered evidence for this reader's watchlist."""
    since = dt.datetime.now(dt.UTC).date() - dt.timedelta(days=days)
    rows: dict[int, Row] = {}
    for summary in timeline.summary_rows(db, user):
        company = summary.company
        rows[company.id] = Row(
            company_id=company.id,
            name=company.name,
            relationship=company.relationship_type.value,
            scale=company.scale.value if company.scale else "unknown",
            mentions=summary.mentions,
        )

    items: list[Item] = []

    def add(**kwargs) -> None:
        if len(items) >= MAX_ITEMS:
            return
        items.append(Item(index=len(items) + 1, **kwargs))

    for development, company, article in timeline.recent_for_user(
        db, user, days=days, limit=MAX_ITEMS
    ):
        row = rows.get(company.id)
        if row is None:
            continue
        row.developments += 1
        row.kinds[development.kind.value] = row.kinds.get(development.kind.value, 0) + 1
        if development.occurred_on and (row.latest is None or development.occurred_on > row.latest):
            row.latest = development.occurred_on
        add(
            company_id=company.id, company=company.name, source="article",
            kind=development.kind.value, headline=development.headline,
            evidence=development.evidence, occurred_on=development.occurred_on,
            url=f"/feed/{development.article_id}",
            verification=development.verification.value,
        )

    companies = list(
        db.scalars(
            select(TrackedCompany).where(
                TrackedCompany.user_id == user.id,
                TrackedCompany.status == WatchStatus.CONFIRMED,
            )
        )
    )
    for company in companies:
        row = rows.get(company.id)
        if row is None:
            continue
        for finding in social_analyse.recent(db, company, limit=10):
            if finding.occurred_on and finding.occurred_on < since:
                continue
            row.findings += 1
            row.kinds[finding.kind.value] = row.kinds.get(finding.kind.value, 0) + 1
            add(
                company_id=company.id, company=company.name, source="post",
                kind=finding.kind.value, headline=finding.headline,
                evidence=finding.evidence, occurred_on=finding.occurred_on,
                url=finding.post.url, verification=finding.verification.value,
            )
        for notice in notices_module.recent_for_company(db, company, limit=5):
            if notice.gone_at is not None and notice.last_seen_at.date() < since:
                continue
            row.notices += 1
            add(
                company_id=company.id, company=company.name, source="notice",
                kind="notice", headline=notice.text[:160],
                evidence=notice.text, occurred_on=notice.first_seen_at.date(),
                url=notice.url, verification="own words",
            )

    ordered = sorted(
        rows.values(), key=lambda r: (-(r.developments + r.findings + r.notices), r.name)
    )
    return ordered, items


def _evidence_block(items: list[Item]) -> str:
    lines = []
    for item in items:
        when = item.occurred_on.isoformat() if item.occurred_on else "date unknown"
        quote = f' -- "{item.evidence[:300]}"' if item.evidence else ""
        lines.append(
            f"[{item.index}] {item.company} | {item.source} | {item.kind} | {when} | "
            f"{item.headline}{quote}"
        )
    return "\n".join(lines)


def _reader(user: User) -> str:
    profile = getattr(user, "profile", None)
    parts = [f"Business: {user.company_name or user.full_name or 'the reader'}"]
    if profile is not None:
        if getattr(profile, "industry", None):
            parts.append(f"Industry: {profile.industry.replace('_', ' ')}")
        city = getattr(profile, "primary_city", None)
        if city:
            parts.append(f"City: {city}")
    return "\n".join(parts)


# -- the reply -----------------------------------------------------------------


def parse(
    payload: dict | None, rows: list[Row], items: list[Item]
) -> tuple[list[Brief], str, list[str]]:
    """Validate a reply and demote what the evidence does not carry."""
    known = {item.index for item in items}
    by_name = {row.name.lower(): row for row in rows}
    gaps: list[str] = []
    briefs: list[Brief] = []

    if not isinstance(payload, dict):
        return briefs, "", gaps

    raw_gaps = payload.get("gaps")
    for raw in raw_gaps if isinstance(raw_gaps, list) else []:
        if isinstance(raw, str) and raw.strip():
            gaps.append(raw.strip())

    raw_companies = payload.get("companies")
    for raw in raw_companies if isinstance(raw_companies, list) else []:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or "").strip()
        row = by_name.get(name.lower())
        moves: list[Move] = []
        raw_moves = raw.get("moves")
        for move in raw_moves if isinstance(raw_moves, list) else []:
            if not isinstance(move, dict):
                continue
            text = str(move.get("text") or "").strip()
            refs: list[int] = []
            cited = move.get("refs")
            for number in cited if isinstance(cited, list) else []:
                if isinstance(number, bool):
                    continue
                if isinstance(number, str) and number.strip().isdigit():
                    number = int(number)
                if isinstance(number, int) and number in known and number not in refs:
                    refs.append(number)
            if not text:
                continue
            if not refs:
                # The rule this module exists for.
                log.info("competitive move demoted: no citation", extra={"company": name})
                gaps.append(
                    f'{name}: "{text}" -- said without a source we hold, so not shown as a move.'
                )
                continue
            moves.append(Move(text=text, refs=refs))

        pressure = str(raw.get("pressure") or "").strip().lower()
        if pressure not in PRESSURES or not moves:
            pressure = None
        briefs.append(
            Brief(
                company_id=row.company_id if row else None,
                name=row.name if row else name,
                summary=str(raw.get("summary") or "").strip(),
                moves=moves,
                pressure=pressure,
                why=str(raw.get("why") or "").strip() if pressure else "",
            )
        )

    overall = str(payload.get("overall") or "").strip()
    return briefs, overall, gaps


# -- the pass ------------------------------------------------------------------


def _key(user: User, days: int, items: list[Item]) -> str:
    fingerprint = ",".join(f"{item.source}:{item.url}" for item in items)
    return llm.prompt_key(TASK, str(user.id), str(days), fingerprint)


def _stored(db: Session, user: User, key: str) -> dict | None:
    """The cached reply if one exists and is fresh, without calling anything."""
    from app.models.monitoring import LlmCache

    row = db.scalars(
        select(LlmCache).where(
            LlmCache.user_id == user.id, LlmCache.task == TASK, LlmCache.prompt_key == key
        )
    ).first()
    if row is None or row.expires_at <= dt.datetime.now(dt.UTC):
        return None
    return json.loads(row.payload)


def analyse(
    db: Session, user: User, days: int = DEFAULT_WINDOW, write: bool = False, client=None
) -> Analysis:
    """The matrix and evidence always; the brief when stored, or when asked for."""
    days = window_for(days)
    rows, items = gather(db, user, days)
    out = Analysis(window_days=days, rows=rows, items=items)
    out.model_available = llm.client_for(TASK, llm.country_of(user)).configured

    if not rows:
        out.limitation = "You are not watching any company yet. Confirm one on the competitors page."
        return out
    if not items:
        out.limitation = (
            "Nothing has been recorded about the companies you watch in this period, "
            "so there is nothing to write a brief from."
        )
        return out

    key = _key(user, days, items)
    payload = _stored(db, user, key)
    if payload is None and write:
        prompt = f"{_reader(user)}\n\n{INSTRUCTIONS}\n\nEVIDENCE\n{_evidence_block(items)}"
        chosen = client or llm.client_for(TASK, llm.country_of(user))

        def build():
            result = chosen.complete(
                system_prompt(), prompt, LlmPurpose.ANALYSIS,
                json_object=True, max_tokens=MAX_TOKENS,
            )
            # `cached` stores the answer and nothing else. The call itself
            # has to reach llm_call_log from here, or the most expensive
            # request in the product is the one the admin cost page cannot
            # see -- and `log_rows` carries the fallback attempt too, when
            # one provider failed and another answered.
            db.add_all(result.log_rows())
            return result

        payload = llm.cached(db, user.id, TASK, key, build)
        if payload is None:
            out.limitation = "The model did not answer. Nothing was stored; try again in a moment."
            return out

    if payload is not None:
        out.briefs, out.overall, out.gaps = parse(payload, rows, items)
        out.written = True
    return out

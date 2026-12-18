"""A market brief, written over what reached this reader and nothing else.

The feed shows the reader what moved, one item at a time, with why it
reached them and what it may cost. This module reads a window of that as
a whole -- every matched article, with the figures read out of it and the
cost band the estimator put on it -- numbers each item, and asks Gemini
what it adds up to: the themes running through the period, what each
means for this business, what to watch, and what the evidence cannot say.

Same rule as the competitive brief, and for the same reason: **a claim
with no valid citation is a gap, not a claim.** The model cites numbers;
a theme, effect or watch item that cites nothing we hold is dropped into
the gaps, and every surviving number links to the article it rests on.
Nothing here estimates a price, a market size or a trend the articles did
not print.
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis import llm
from app.analysis.charter import system_prompt
from app.logging import get_logger
from app.models.enums import LlmPurpose
from app.models.impact import ImpactEstimate
from app.models.user import User
from app.users import feed as feed_module

log = get_logger("analysis")

TASK = "market_analysis"
WINDOW_CHOICES = (30, 90, 180, 365)
DEFAULT_WINDOW = 90
MAX_ITEMS = 30
# Eighteen items produced a reply that ran past 2,600 tokens and arrived
# cut off mid-JSON, which the client reports as "not valid JSON" and this
# module reports as "did not answer". The budget is sized for thirty.
MAX_TOKENS = 5000

INSTRUCTIONS = """Your task: write a short market brief for the business described above, from \
the numbered evidence below and NOTHING else.

The evidence is the reporting that reached this business in the period: what \
each article said, the figures that were read out of it, and where our estimator \
put a cost band on it for this business.

Rules:
- Every "theme", "effect" and "watch" item must cite the numbers it rests on in \
"refs". What you cannot cite, do not write.
- A theme is something several items share, or one item big enough to stand \
alone. Say what happened; do not forecast.
- An effect is what a theme means for THIS business, in plain words, and only \
where the evidence supports it. Never invent a figure: if the evidence carries a \
cost band, you may repeat it; if it does not, say the effect without a number.
- "watch" are things worth watching next, each citing the item that raises it.
- "gaps" are what a reader would want to know that this evidence cannot tell \
them. Be specific.
- "overall" is two plain sentences.

Return JSON exactly:
{"themes": [{"title": "...", "text": "...", "refs": [1, 2]}], \
"effects": [{"text": "...", "refs": [3]}], "watch": [{"text": "...", "refs": [4]}], \
"overall": "...", "gaps": ["..."]}"""


@dataclass
class Item:
    index: int
    article_id: int
    title: str
    source_name: str | None
    published_at: dt.datetime | None
    topic: str | None
    urgency: str | None
    summary: str | None
    why: str
    figures: list[str] = field(default_factory=list)
    band: str | None = None


@dataclass
class Cited:
    text: str
    refs: list[int]
    title: str = ""


@dataclass
class Analysis:
    window_days: int
    items: list[Item]
    themes: list[Cited] = field(default_factory=list)
    effects: list[Cited] = field(default_factory=list)
    watch: list[Cited] = field(default_factory=list)
    overall: str = ""
    gaps: list[str] = field(default_factory=list)
    written: bool = False
    model_available: bool = False
    limitation: str = ""


def window_for(days: int | None) -> int:
    return days if days in WINDOW_CHOICES else DEFAULT_WINDOW


def _pct(value) -> str:
    v = abs(float(value)) * 100
    return f"{v:.0f}%" if v >= 10 else f"{v:.1f}%" if v >= 1 else f"{v:.2f}%"


def _bands(db: Session, user: User, article_ids: list[int]) -> dict[int, str]:
    """The cost band the estimator put on each article for this reader."""
    if not article_ids:
        return {}
    out: dict[int, str] = {}
    for estimate in db.scalars(
        select(ImpactEstimate).where(
            ImpactEstimate.user_id == user.id,
            ImpactEstimate.article_id.in_(article_ids),
        )
    ):
        if (
            not estimate.estimated
            or estimate.impact_low_pct is None
            or estimate.impact_high_pct is None
        ):
            continue
        low, high = sorted(
            (float(estimate.impact_low_pct), float(estimate.impact_high_pct)), key=abs
        )
        sign = "saves " if (low + high) < 0 else ""
        out[estimate.article_id] = f"{sign}{_pct(low)} – {_pct(high)} of monthly cost"
    return out


def gather(db: Session, user: User, days: int = DEFAULT_WINDOW) -> list[Item]:
    """The reader's matched reporting in the window, numbered."""
    # The window is in the query. Filtering the newest thirty afterwards
    # meant every window returned the same thirty items for any reader
    # with that many in a month -- and four identical briefs were cached
    # and paid for, one per window. `with_facts` is one query for every
    # item's figures rather than one per item.
    since = dt.datetime.now(dt.UTC) - dt.timedelta(days=days)
    feed_items, _ = feed_module.browse(
        db, user, limit=MAX_ITEMS, since=since, with_facts=True
    )
    bands = _bands(db, user, [entry.article.id for entry in feed_items])

    items: list[Item] = []
    for entry in feed_items:
        article = entry.article
        figures = []
        for fact in getattr(article, "facts", None) or []:
            label = (fact.commodity or "figure").replace("_", " ")
            unit = (fact.unit or "").replace("_", " ")
            if fact.previous_value is not None and fact.new_value is not None:
                figures.append(f"{label} {fact.previous_value} -> {fact.new_value} {unit}".strip())
            elif fact.new_value is not None:
                figures.append(f"{label} {fact.new_value} {unit}".strip())
        topic = article.effective_topic
        urgency = article.effective_urgency
        items.append(
            Item(
                index=len(items) + 1,
                article_id=article.id,
                title=article.display_title,
                source_name=article.source.name if article.source else None,
                published_at=article.published_at,
                topic=topic.value if topic else None,
                urgency=urgency.value if urgency else None,
                summary=article.effective_summary,
                why=feed_module.explain_match(entry.match),
                figures=figures,
                band=bands.get(article.id),
            )
        )
    return items


def _evidence_block(items: list[Item]) -> str:
    lines = []
    for item in items:
        when = item.published_at.date().isoformat() if item.published_at else "date unknown"
        parts = [f"[{item.index}] {when} | {item.topic or 'other'} | {item.urgency or ''} | {item.title}"]
        if item.summary:
            parts.append(f"    {item.summary[:240]}")
        if item.figures:
            parts.append("    figures: " + "; ".join(item.figures[:4]))
        if item.band:
            parts.append(f"    estimated for this business: {item.band}")
        lines.append("\n".join(parts))
    return "\n".join(lines)


def _reader(user: User) -> str:
    profile = getattr(user, "profile", None)
    parts = [f"Business: {user.company_name or user.full_name or 'the reader'}"]
    if profile is not None:
        if getattr(profile, "industry", None):
            parts.append(f"Industry: {profile.industry.replace('_', ' ')}")
        if getattr(profile, "primary_city", None):
            parts.append(f"City: {profile.primary_city}")
        if getattr(profile, "main_materials", None):
            parts.append(f"Buys: {profile.main_materials}")
    return "\n".join(parts)


def _cited_list(raw, known: set[int], gaps: list[str], label: str, titled: bool = False) -> list[Cited]:
    out: list[Cited] = []
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, dict):
            continue
        text = str(entry.get("text") or "").strip()
        title = str(entry.get("title") or "").strip() if titled else ""
        if not text and not title:
            continue
        refs: list[int] = []
        cited = entry.get("refs")
        for number in cited if isinstance(cited, list) else []:
            if isinstance(number, bool):
                continue
            if isinstance(number, str) and number.strip().isdigit():
                number = int(number)
            if isinstance(number, int) and number in known and number not in refs:
                refs.append(number)
        if not refs:
            log.info("market brief claim demoted: no citation", extra={"detail": label})
            gaps.append(f'{label}: "{title or text}" -- said without a source we hold, so not shown.')
            continue
        out.append(Cited(text=text or title, refs=refs, title=title))
    return out


def parse(
    payload: dict | None, items: list[Item]
) -> tuple[list[Cited], list[Cited], list[Cited], str, list[str]]:
    known = {item.index for item in items}
    gaps: list[str] = []
    if not isinstance(payload, dict):
        return [], [], [], "", gaps
    raw_gaps = payload.get("gaps")
    for raw in raw_gaps if isinstance(raw_gaps, list) else []:
        if isinstance(raw, str) and raw.strip():
            gaps.append(raw.strip())
    themes = _cited_list(payload.get("themes"), known, gaps, "theme", titled=True)
    effects = _cited_list(payload.get("effects"), known, gaps, "effect")
    watch = _cited_list(payload.get("watch"), known, gaps, "watch")
    overall = str(payload.get("overall") or "").strip()
    return themes, effects, watch, overall, gaps


def _key(user: User, days: int, items: list[Item]) -> str:
    return llm.prompt_key(TASK, str(user.id), str(days), ",".join(str(i.article_id) for i in items))


def _stored(db: Session, user: User, key: str) -> dict | None:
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
    days = window_for(days)
    items = gather(db, user, days)
    out = Analysis(window_days=days, items=items)
    out.model_available = llm.client_for(TASK, llm.country_of(user)).configured
    if not items:
        out.limitation = (
            "Nothing reached your business in this period, so there is nothing to write a brief from."
        )
        return out

    key = _key(user, days, items)
    payload = _stored(db, user, key)
    if payload is None and write:
        prompt = f"{_reader(user)}\n\n{INSTRUCTIONS}\n\nEVIDENCE\n{_evidence_block(items)}"
        chosen = client or llm.client_for(TASK, llm.country_of(user))
        payload = llm.cached(
            db, user.id, TASK, key,
            lambda: chosen.complete(
                system_prompt(), prompt, LlmPurpose.ANALYSIS, json_object=True, max_tokens=MAX_TOKENS
            ),
        )
        if payload is None:
            out.limitation = "The model did not answer. Nothing was stored; try again in a moment."
            return out
    if payload is not None:
        out.themes, out.effects, out.watch, out.overall, out.gaps = parse(payload, items)
        out.written = True
    return out

"""Why a story matters to a business like this one, and what to do about it.

Per-article analysis is shared and generic: a topic, an urgency, a
summary, the figures. Per business there are match reasons and, for six
topics, the impact estimator's arithmetic. Between the two sits a short
reading a reader keeps asking for -- *so what, for me?* -- and this module
writes it, under rules that keep it honest:

**One answer per segment, not per reader.** The prompt carries the
business's industry, type and country and nothing else about it: not its
name, its description, its revenue, its costs, its city. Every business in
the same segment therefore gets the same reading, and one call serves all
of them. `segment_key` is a hash of those three fields.

**No new figure.** The model may rely on the facts extracted from the
story and may repeat them; it may not produce a number of its own. Every
figure in the output is checked against the figures in the stored facts
(values and evidence sentences), and a sentence that carries one not found
there is dropped. Money is the impact estimator's alone.

**Nothing rather than filler.** When the story gives too little to say
anything useful the model returns an empty reading, a row is stored so
the question is not asked again, and the page shows nothing.

**Labelled.** Every reading is "our reading, not a fact" on the page, and
the API says so in words.

Generated only for stories that reached at least one reader at medium or
high urgency, capped per pass, on Groq (`article_implication` is not a
deep task and carries no reader's own data).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.charter import system_prompt
from app.business.industries import industry_by_slug
from app.logging import get_logger
from app.models.content import Article, ArticleImplication, ExtractedFact, Story
from app.models.enums import LlmPurpose, Urgency
from app.models.matching import Match
from app.models.user import BusinessProfile, User

log = get_logger("implications")

TASK_NAME = "article_implication"
MAX_TOKENS = 700
#: Stories read per pass. Each is one Groq call.
PER_PASS = 20
#: What the page prints beside every reading. In the API as `label`.
LABEL = "our reading, not a fact"

TASK = """Your task: tell a business of the kind described what one news development means for it, in a few plain sentences.

You are given the kind of business (industry, type, country) and nothing else about it; the headline and summary of the development; and the figures that were read from the article, each numbered. Those figures are the only numbers that exist.

Rules:
- "why_it_matters": one or two sentences on how this reaches a business of this kind. Plain words.
- "what_to_watch": one sentence on what would make it matter more or less.
- "suggested_actions": up to three short, practical things such a business could do. May be empty.
- "basis": the numbers of the figures you relied on. Only those.
- "confidence": "low", "medium" or "high" -- how directly the development bears on this kind of business.
- Never write a number that is not among the figures given. No estimates, no percentages, no prices, no dates of your own. If you need a number that is not given, say "the figure in the article" instead.
- Do not address the reader as "you" with claims about their own business; you know only its kind.
- If the development gives too little to say anything useful for this kind of business, return {"why_it_matters": ""} and nothing else.

Return JSON exactly:
{"why_it_matters": "...", "what_to_watch": "...", "suggested_actions": ["..."], "basis": [1], "confidence": "low|medium|high"}"""


# -- the segment ----------------------------------------------------------------------


@dataclass(frozen=True)
class Segment:
    industry: str
    business_type: str
    country: str

    @property
    def key(self) -> str:
        raw = f"{self.industry}|{self.business_type}|{self.country}".lower()
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def describe(self) -> str:
        label = industry_by_slug(self.industry).label if self.industry else "unknown industry"
        kind = self.business_type.replace("_", " ") if self.business_type else "a business"
        return f"Industry: {label}\nType: {kind}\nCountry: {self.country or 'not stated'}"


def segment_of(profile: BusinessProfile | None) -> Segment | None:
    """The three fields and only those. There is no sub-industry on the
    profile; the industry slug is as fine as the product's own taxonomy."""
    if profile is None or not getattr(profile, "industry", None):
        return None
    kind = getattr(profile, "business_type", None)
    return Segment(
        industry=str(profile.industry),
        business_type=str(getattr(kind, "value", kind) or ""),
        country=str(getattr(profile, "country", None) or "PK").upper(),
    )


# -- the figures, and the rule about them ------------------------------------------------

_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def figures_in(text: str | None) -> set[str]:
    """Every number in a text, as written minus thousands separators, so
    "18,700" and "18700" are one figure and "18.7" is another."""
    if not text:
        return set()
    return {match.group(0).replace(",", "") for match in _NUMBER.finditer(text)}


def _as_written(value) -> set[str]:
    """A stored numeric column, in the forms a model would reasonably write
    it: "55", "55.0", "55.00"."""
    if value is None:
        return set()
    number = float(value)
    forms = {f"{number:.4f}".rstrip("0").rstrip("."), f"{number:.0f}", f"{number:.1f}", f"{number:.2f}"}
    return {form.replace(",", "") for form in forms}


def allowed_figures(facts: list[ExtractedFact]) -> set[str]:
    """The numbers that exist: the facts' values, and every number in their
    evidence sentences (a year, a date, a rate the model may repeat)."""
    allowed: set[str] = set()
    for fact in facts:
        for value in (fact.magnitude, fact.previous_value, fact.new_value):
            allowed |= _as_written(value)
        allowed |= figures_in(fact.evidence)
        if fact.effective_date:
            allowed.add(str(fact.effective_date.year))
            allowed.add(str(fact.effective_date.day))
    return allowed


def strip_new_figures(text: str, allowed: set[str]) -> str:
    """Drop every sentence that carries a figure not in `allowed`.

    Sentence by sentence rather than number by number: a sentence whose
    number is gone is a sentence that no longer says what it said.
    """
    if not text:
        return ""
    kept = []
    for sentence in re.split(r"(?<=[.!?])\s+", text.strip()):
        if figures_in(sentence) - allowed:
            continue
        kept.append(sentence)
    return " ".join(kept).strip()


@dataclass
class Reading:
    why_it_matters: str = ""
    what_to_watch: str = ""
    suggested_actions: list[str] = field(default_factory=list)
    basis: list[int] = field(default_factory=list)
    confidence: str = "low"

    @property
    def empty(self) -> bool:
        return not self.why_it_matters


def parse(payload: dict | None, facts: list[ExtractedFact]) -> Reading:
    """The model's answer, held to the rules. An empty reading is a valid
    answer and the caller stores it as such."""
    if not isinstance(payload, dict):
        return Reading()
    allowed = allowed_figures(facts)
    fact_ids = {fact.id for fact in facts}

    why = strip_new_figures(" ".join(str(payload.get("why_it_matters") or "").split()), allowed)
    if not why:
        return Reading()
    watch = strip_new_figures(" ".join(str(payload.get("what_to_watch") or "").split()), allowed)
    actions: list[str] = []
    for raw in payload.get("suggested_actions") or []:
        text = strip_new_figures(" ".join(str(raw or "").split()), allowed)
        if text and text not in actions:
            actions.append(text[:300])
    basis: list[int] = []
    for raw in payload.get("basis") or []:
        try:
            number = int(raw)
        except (TypeError, ValueError):
            continue
        if number in fact_ids and number not in basis:
            basis.append(number)
    confidence = str(payload.get("confidence") or "low").strip().lower()
    if confidence not in ("low", "medium", "high"):
        confidence = "low"
    return Reading(
        why_it_matters=why[:600],
        what_to_watch=watch[:300],
        suggested_actions=actions[:3],
        basis=basis,
        confidence=confidence,
    )


# -- the prompt ----------------------------------------------------------------------------


def describe_facts(facts: list[ExtractedFact]) -> str:
    if not facts:
        return "(no figures were read from the article)"
    lines = []
    for fact in facts:
        parts = [f"[{fact.id}]"]
        if fact.commodity:
            parts.append(fact.commodity.replace("_", " "))
        if fact.direction:
            parts.append(str(getattr(fact.direction, "value", fact.direction)))
        if fact.magnitude is not None:
            parts.append(f"{float(fact.magnitude):g} {fact.unit or ''}".strip())
        if fact.previous_value is not None and fact.new_value is not None:
            parts.append(f"from {float(fact.previous_value):g} to {float(fact.new_value):g}")
        line = " ".join(parts)
        if fact.evidence:
            line += f' -- "{fact.evidence[:200]}"'
        lines.append(line)
    return "\n".join(lines)


def build_prompt(segment: Segment, article: Article, facts: list[ExtractedFact]) -> str:
    return (
        f"The kind of business:\n{segment.describe()}\n\n"
        f"The development:\nHeadline: {article.display_title}\n"
        f"Summary: {article.effective_summary or '(none)'}\n\n"
        f"The figures read from the article:\n{describe_facts(facts)}"
    )


# -- generating and storing -----------------------------------------------------------------


def _lead_article(db: Session, story: Story) -> Article | None:
    if story.lead_article_id:
        article = db.get(Article, story.lead_article_id)
        if article is not None:
            return article
    return db.scalars(
        select(Article).where(Article.story_id == story.id).order_by(Article.id).limit(1)
    ).first()


def generate(db: Session, story: Story, segment: Segment, client=None) -> ArticleImplication | None:
    """One reading for one story and one segment, stored. Returns the row,
    or None when the story has no article to read."""
    from app.analysis import llm

    article = _lead_article(db, story)
    if article is None:
        return None
    facts = list(db.scalars(select(ExtractedFact).where(ExtractedFact.article_id == article.id)))
    prompt = build_prompt(segment, article, facts)

    if client is not None:
        answer = client.complete(
            system=system_prompt(TASK), user=prompt,
            purpose=LlmPurpose.ANALYSIS, max_tokens=MAX_TOKENS,
        )
    else:
        answer = llm.complete(
            TASK_NAME, system=system_prompt(TASK), user=prompt,
            purpose=LlmPurpose.ANALYSIS, max_tokens=MAX_TOKENS,
        )
    db.add_all(answer.log_rows())
    if not answer.ok:
        log.warning(
            "implication not written",
            extra={"story_id": story.id, "detail": (answer.error or "")[:200]},
        )
        return None

    reading = parse(answer.data, facts)
    row = ArticleImplication(
        story_id=story.id,
        segment_key=segment.key,
        industry=segment.industry,
        business_type=segment.business_type or None,
        country=segment.country,
        why_it_matters=reading.why_it_matters or None,
        what_to_watch=reading.what_to_watch or None,
        suggested_actions=reading.suggested_actions,
        basis=reading.basis,
        confidence=reading.confidence,
        model=getattr(answer, "model", None),
        created_at=dt.datetime.now(dt.UTC),
    )
    db.add(row)
    db.flush()
    return row


def pending(db: Session, limit: int = PER_PASS) -> list[tuple[Story, Segment]]:
    """(story, segment) pairs owed a reading: a story that reached at least
    one reader at medium or high urgency, for each segment those readers
    are in, with no row yet. Two readers in one segment are one pair."""
    rows = db.execute(
        select(Article.story_id, BusinessProfile.industry, BusinessProfile.business_type, BusinessProfile.country)
        .join(Match, Match.article_id == Article.id)
        .join(User, User.id == Match.user_id)
        .join(BusinessProfile, BusinessProfile.user_id == User.id)
        .where(
            Article.story_id.is_not(None),
            Article.urgency.in_((Urgency.MEDIUM, Urgency.HIGH)),
            User.is_active.is_(True),
        )
        .order_by(Match.matched_at.desc())
        .limit(limit * 20)
    ).all()
    wanted: list[tuple[int, Segment]] = []
    seen: set[tuple[int, str]] = set()
    for story_id, industry, business_type, country in rows:
        segment = Segment(
            industry=str(industry or ""),
            business_type=str(getattr(business_type, "value", business_type) or ""),
            country=str(country or "PK").upper(),
        )
        if not segment.industry or (story_id, segment.key) in seen:
            continue
        seen.add((story_id, segment.key))
        wanted.append((story_id, segment))
    if not wanted:
        return []

    done = {
        (story_id, key)
        for story_id, key in db.execute(
            select(ArticleImplication.story_id, ArticleImplication.segment_key).where(
                ArticleImplication.story_id.in_({s for s, _ in wanted})
            )
        ).all()
    }
    out: list[tuple[Story, Segment]] = []
    for story_id, segment in wanted:
        if (story_id, segment.key) in done:
            continue
        story = db.get(Story, story_id)
        if story is not None:
            out.append((story, segment))
        if len(out) >= limit:
            break
    return out


def run(db: Session, limit: int = PER_PASS, client=None) -> int:
    """One pass. Returns how many readings were written (empty ones count:
    they are an answer, and they stop the question being asked again)."""
    written = 0
    for story, segment in pending(db, limit):
        try:
            if generate(db, story, segment, client) is not None:
                written += 1
            db.commit()
        except Exception as exc:  # noqa: BLE001 -- one story must not end the pass
            db.rollback()
            log.warning(
                "implication failed", extra={"story_id": story.id, "detail": f"{type(exc).__name__}: {exc}"[:200]},
            )
    log.info("implications pass finished", extra={"written": written})
    return written


# -- reading them back ------------------------------------------------------------------------


def for_user(db: Session, user: User, article: Article) -> ArticleImplication | None:
    """The reading for this reader's segment, if the story has one. An
    empty reading (nothing useful to say) answers None, so the page shows
    nothing rather than a blank card."""
    segment = segment_of(getattr(user, "profile", None))
    if segment is None or not article.story_id:
        return None
    row = db.scalars(
        select(ArticleImplication).where(
            ArticleImplication.story_id == article.story_id,
            ArticleImplication.segment_key == segment.key,
        )
    ).first()
    if row is None or not row.why_it_matters:
        return None
    return row


def for_stories(db: Session, user: User, story_ids: list[int]) -> dict[int, ArticleImplication]:
    """The readings for many stories at once, for the overview."""
    segment = segment_of(getattr(user, "profile", None))
    ids = [s for s in story_ids if s]
    if segment is None or not ids:
        return {}
    rows = db.scalars(
        select(ArticleImplication).where(
            ArticleImplication.story_id.in_(ids),
            ArticleImplication.segment_key == segment.key,
            ArticleImplication.why_it_matters.is_not(None),
        )
    ).all()
    return {row.story_id: row for row in rows}

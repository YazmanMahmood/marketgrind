"""What the corpus knows about a venture, and what it does not.

§3 asks for an evaluation across nine dimensions: market size and demand,
the competitor landscape, business model, entry barriers, industry trends,
customer segments, pricing and positioning, risks and opportunities, and
geographic expansion. It also says, in the same breath, **do not invent
market sizes, financial projections or competitor information.**

Those two sentences are in tension, and resolving them honestly is the whole
design of this module. We hold a corpus of Pakistani news, the figures read
out of it, a dependency catalogue and whatever competitors a business
tracks. We hold nothing at all about market sizes, demand curves, customer
segment counts or pricing benchmarks. A model asked the nine questions
without that said out loud will answer all nine, and the four it cannot
answer will read exactly like the five it can.

**So a finding with no usable citation is not a finding.** `parse` demotes
it to a gap. That is the same guarantee `app/competitors/timeline.py` gives
for developments and `app/analysis/verify.py` gives for figures, applied to
the surface where breaking it would be most expensive: a market size is the
number somebody raises money against.

**Gaps are the output, not the absence of one.** A dimension we cannot
answer comes back saying so, with what it would take. "We hold no demand
figures for furniture retail in Pakistan; that needs a survey or a
subscription we do not have" is a true and useful answer. A paragraph of
plausible prose in its place is neither.

**The evidence is numbered and the model cites by number.** Every citation
is checked against what was actually supplied, so a reference to a source
that was never sent is dropped rather than rendered as a link to nothing.

**Nothing here is tenant-blind.** The industry evidence -- prices and news
-- is corpus-wide and the same for everyone, which is correct: a cement
price is not one business's property. The competitor half is scoped to the
asking user's own tracked companies, because a watchlist is a list of who a
business considers a rival and is nobody else's business.

Routed as a deep task. This is judgement over assembled evidence, runs once
per idea rather than once per article, and is cached per user for a
fortnight -- re-reading the same evaluation should not re-buy it.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.analysis.charter import system_prompt
from app.business.industries import industry_by_slug
from app.countries import by_code
from app.logging import get_logger
from app.models.content import Article, ArticleIndustry, ExtractedFact
from app.models.enums import LlmPurpose, WatchStatus
from app.models.user import CompanyDevelopment, TrackedCompany, User

log = get_logger("startup")

#: How far back the evidence reaches. Long enough that a seasonal input
#: price has moved more than once; short enough that "recent" means it.
WINDOW = dt.timedelta(days=180)

MAX_FACTS = 14
MAX_ARTICLES = 14
MAX_COMPETITORS = 10

MAX_TOKENS = 2600

MAX_IDEA = 600

#: The nine §3 asks for, in the order it asks for them. The order is the
#: reading order of the page, and it is deliberate: a reader meets what we
#: do not know before what we do, rather than after.
DIMENSIONS: tuple[tuple[str, str], ...] = (
    ("market", "Market size and demand"),
    ("competitors", "Competitor landscape"),
    ("business_model", "Business model and revenue"),
    ("barriers", "Barriers to entry"),
    ("trends", "Industry trends"),
    ("customers", "Customer segments"),
    ("pricing", "Pricing and positioning"),
    ("risks", "Risks and opportunities"),
    ("expansion", "Geographic expansion"),
)

DIMENSION_KEYS = frozenset(key for key, _ in DIMENSIONS)

LABELS = dict(DIMENSIONS)

TASK = """Your task: evaluate one business idea against the evidence below, \
one section per dimension.

The evidence is all you have. You have no knowledge of Pakistani market \
sizes, demand, company revenues, funding or customer numbers, and nothing \
you remember about this industry counts as evidence here.

For each dimension, do ONE of two things:

1. Answer it, citing the evidence by number like [3]. Every factual claim \
needs a citation. If the evidence supports only part of the dimension, \
answer that part and say what is missing.
2. Say we cannot answer it. Set "answered" to false, leave "finding" empty, \
and put in "gap" what would be needed -- a survey, a filing, a subscription, \
a question for the founder.

Choosing option 2 is correct and common. Market size, demand, customer \
segment sizes and competitor revenues are not in the evidence below and \
almost never will be. Do not estimate them, do not reason towards them from \
input prices, and do not describe them in general terms to avoid saying no.

Rules for this task specifically:
- Never state a market size, a growth rate, a revenue, a valuation, a \
funding amount or a customer count unless it appears in the evidence with a \
number. If it does not, that dimension is a gap.
- Cite only numbers that appear in the evidence. Never compute, total, \
convert or extrapolate one.
- Competitors: name only companies that appear in the evidence. Do not \
recall competitors from memory.
- Two or three sentences per finding. This is a briefing, not an essay.
- Address the founder as "you".

Dimensions, by key: market | competitors | business_model | barriers | \
trends | customers | pricing | risks | expansion

Return JSON exactly:
{"sections": [{"dimension": "market", "answered": false, "finding": "", \
"gap": "...", "used": []}, {"dimension": "trends", "answered": true, \
"finding": "...", "gap": "", "used": [2, 5]}], "summary": "..."}

"summary" is two sentences on what the evidence does and does not let anyone \
say about this idea. It cites nothing and claims nothing new."""


@dataclass
class Source:
    """One numbered piece of evidence, as the model sees it and as we cite it."""

    index: int
    kind: str  # "price" | "news" | "competitor"
    text: str
    article_id: int | None = None
    url: str | None = None
    title: str | None = None
    published_at: dt.datetime | None = None


@dataclass
class Evidence:
    """Everything retrieved for one evaluation."""

    industry_slug: str = ""
    industry_label: str = ""
    country_code: str = ""
    country_name: str = ""
    sources: list[Source] = field(default_factory=list)
    #: What the catalogue says this trade buys. Structural knowledge rather
    #: than a claim about the market, so it is given to the model as context
    #: and is not citable.
    inputs: tuple[str, ...] = ()

    @property
    def is_empty(self) -> bool:
        return not self.sources

    def by_index(self) -> dict[int, Source]:
        return {source.index: source for source in self.sources}

    def as_prompt(self, idea: str) -> str:
        parts = [
            f"THE IDEA\n{idea}",
            f"TRADE\n{self.industry_label} in {self.country_name}",
        ]
        if self.inputs:
            parts.append(
                "WHAT THIS TRADE BUYS (our catalogue, not a market claim)\n"
                + ", ".join(self.inputs)
            )

        for kind, heading in (
            ("price", "PRICES READ OUT OF ARTICLES"),
            ("news", "RECENT NEWS IN THIS TRADE"),
            ("competitor", "COMPANIES THIS BUSINESS ALREADY TRACKS"),
        ):
            lines = [
                f"[{source.index}] {source.text}"
                for source in self.sources
                if source.kind == kind
            ]
            if lines:
                parts.append(f"{heading}\n" + "\n".join(lines))

        if not self.sources:
            parts.append(
                "NO EVIDENCE\nWe hold nothing on this trade in this market. "
                "Every dimension below is a gap."
            )
        return "\n\n".join(parts)


@dataclass
class Section:
    """One dimension, answered or not."""

    dimension: str
    label: str
    answered: bool
    finding: str = ""
    gap: str = ""
    used: list[Source] = field(default_factory=list)


@dataclass
class Evaluation:
    """The whole evaluation, as the interface shows it."""

    idea: str = ""
    industry_label: str = ""
    country_name: str = ""
    summary: str = ""
    sections: list[Section] = field(default_factory=list)
    sources: list[Source] = field(default_factory=list)
    #: Said plainly when there was nothing to reason from at all. Not an
    #: error: a trade we hold no articles for is an ordinary state, and one
    #: the interface should explain rather than render as nine blank rows.
    limitation: str = ""

    @property
    def answered_count(self) -> int:
        return sum(1 for section in self.sections if section.answered)


def _fact_line(fact: ExtractedFact, article: Article) -> str:
    """One price, written so the model cannot mistake it for a market figure."""
    bits = [fact.commodity or "unnamed"]
    if fact.previous_value is not None and fact.new_value is not None:
        bits.append(f"{float(fact.previous_value):g} to {float(fact.new_value):g}")
    elif fact.magnitude is not None:
        direction = fact.direction.value if fact.direction else "changed"
        bits.append(f"{direction} {float(fact.magnitude):g}")
    if fact.unit:
        bits.append(fact.unit)
    when = fact.effective_date or (
        article.published_at.date() if article.published_at else None
    )
    if when:
        bits.append(f"({when:%d %b %Y})")
    return " ".join(bits) + f" — {article.display_title[:90]}"


def retrieve(
    db: Session,
    user: User,
    industry_slug: str,
    country_code: str,
    window: dt.timedelta = WINDOW,
) -> Evidence:
    """Assemble what we hold on this trade in this market.

    Three kinds, numbered in one sequence so a citation is unambiguous:
    prices read out of articles, recent news in the trade, and the companies
    this business already tracks.

    The first two are corpus-wide and identical for every user -- a cement
    price is not one business's property. The third is scoped to the asking
    user, because a watchlist is a list of who a business considers a rival.
    """
    industry = industry_by_slug(industry_slug)
    country = by_code(country_code)
    since = dt.datetime.now(dt.UTC) - window

    evidence = Evidence(
        industry_slug=industry.slug,
        industry_label=industry.label,
        country_code=country.code,
        country_name=country.name,
        inputs=industry.commodities[:14],
    )

    index = 0

    if industry.commodities:
        rows = db.execute(
            select(ExtractedFact, Article)
            .join(Article, Article.id == ExtractedFact.article_id)
            .where(
                ExtractedFact.commodity.in_(industry.commodities),
                Article.published_at >= since,
            )
            .order_by(Article.published_at.desc().nullslast())
            .limit(MAX_FACTS)
        ).all()
        for fact, article in rows:
            index += 1
            evidence.sources.append(
                Source(
                    index=index,
                    kind="price",
                    text=_fact_line(fact, article),
                    article_id=article.id,
                    url=article.url,
                    title=article.display_title,
                    published_at=article.published_at,
                )
            )

    labels = list(industry.all_labels)
    articles = db.scalars(
        select(Article)
        .join(ArticleIndustry, ArticleIndustry.article_id == Article.id)
        .where(ArticleIndustry.industry.in_(labels), Article.published_at >= since)
        .order_by(Article.published_at.desc().nullslast())
        .limit(MAX_ARTICLES)
    ).all()
    for article in articles:
        index += 1
        summary = article.effective_summary or ""
        evidence.sources.append(
            Source(
                index=index,
                kind="news",
                text=(
                    f"{article.published_at:%d %b %Y} · {article.display_title}"
                    if article.published_at
                    else article.display_title
                )
                + (f"\n     {summary[:260]}" if summary else ""),
                article_id=article.id,
                url=article.url,
                title=article.display_title,
                published_at=article.published_at,
            )
        )

    companies = db.scalars(
        select(TrackedCompany)
        .where(
            TrackedCompany.user_id == user.id,
            TrackedCompany.status == WatchStatus.CONFIRMED,
        )
        .order_by(TrackedCompany.name)
        .limit(MAX_COMPETITORS)
    ).all()
    for company in companies:
        latest = db.scalars(
            select(CompanyDevelopment)
            .where(CompanyDevelopment.tracked_company_id == company.id)
            .order_by(desc(CompanyDevelopment.occurred_on))
            .limit(1)
        ).first()
        index += 1
        text = company.name
        if company.sector:
            text += f" ({company.sector})"
        if latest is not None:
            text += f" — most recently: {latest.headline}"
        evidence.sources.append(
            Source(index=index, kind="competitor", text=text)
        )

    return evidence


def parse(payload: dict | None, evidence: Evidence) -> Evaluation:
    """Validate a reply, and demote anything the evidence does not carry.

    The demotion is the point, and it is worth being precise about what it
    catches. A model asked for a market size with no market size in front of
    it does not refuse -- it writes a fluent paragraph with no citation, or
    cites a price article that says nothing about market size. The first is
    caught here: **a finding claiming to be answered with no valid citation
    becomes a gap.** The second cannot be caught by code, which is why the
    prompt forbids reasoning towards a market size from input prices and why
    the page shows the cited source under every claim.

    A dimension the model forgot entirely comes back as a gap too. Nine
    sections go out whatever the model returns, because a page that silently
    drops the question it could not answer is a page that looks complete.
    """
    known = evidence.by_index()
    seen: dict[str, Section] = {}

    if isinstance(payload, dict):
        for raw in payload.get("sections") or []:
            if not isinstance(raw, dict):
                continue
            key = str(raw.get("dimension") or "").strip().lower()
            if key not in DIMENSION_KEYS or key in seen:
                continue

            finding = str(raw.get("finding") or "").strip()
            gap = str(raw.get("gap") or "").strip()

            used: list[Source] = []
            # A list, not anything iterable. `"used": "1"` iterates to the
            # character "1" and would be read as a citation of source 1 --
            # a malformed field quietly becoming a reference.
            cited = raw.get("used")
            for number in cited if isinstance(cited, list) else []:
                # Whole numbers only. `int(1.5)` is 1, so coercing would turn
                # a nonsense citation into a confident link to the first
                # source, under a claim that source may not support.
                if isinstance(number, bool) or not isinstance(number, int):
                    if isinstance(number, str) and number.strip().isdigit():
                        number = int(number)
                    else:
                        continue
                source = known.get(number)
                if source is not None and source not in used:
                    used.append(source)

            answered = bool(raw.get("answered")) and bool(finding)

            # The rule this module exists for. An answer with nothing behind
            # it is the failure mode, not an edge case: it is what a model
            # produces when asked a question the evidence cannot answer.
            if answered and not used:
                log.info(
                    "startup finding demoted: no usable citation",
                    extra={"dimension": key},
                )
                answered = False
                gap = gap or (
                    "We hold no source that supports this, and an answer "
                    "without one would be a guess."
                )
                finding = ""

            seen[key] = Section(
                dimension=key,
                label=LABELS[key],
                answered=answered,
                finding=finding if answered else "",
                gap="" if answered else (gap or _default_gap(key)),
                used=used if answered else [],
            )

    sections = [
        seen.get(key)
        or Section(
            dimension=key,
            label=label,
            answered=False,
            gap=_default_gap(key),
        )
        for key, label in DIMENSIONS
    ]

    summary = ""
    if isinstance(payload, dict):
        summary = str(payload.get("summary") or "").strip()[:800]

    return Evaluation(
        industry_label=evidence.industry_label,
        country_name=evidence.country_name,
        summary=summary,
        sections=sections,
        sources=list(evidence.sources),
    )


def _default_gap(dimension: str) -> str:
    """What a dimension says when nothing answered it.

    Written out per dimension rather than one shared sentence, because "we
    could not answer this" nine times reads as a broken page, and naming
    what each one would actually take reads as an honest one.
    """
    return {
        "market": (
            "We hold no market size or demand figures. That needs an industry "
            "report or a statistics-bureau release, neither of which is in our "
            "sources."
        ),
        "competitors": (
            "No competitors have been confirmed for this business yet. Add them "
            "on the competitors page, or run discovery, and this becomes "
            "answerable."
        ),
        "business_model": (
            "Revenue models are not something our sources report. This is a "
            "question for you rather than for the corpus."
        ),
        "barriers": (
            "We hold nothing on licensing, capital requirements or incumbency "
            "in this trade."
        ),
        "trends": (
            "Not enough recent articles in this trade to show a direction. The "
            "feed fills as collection runs."
        ),
        "customers": (
            "Customer segments and their sizes are not in our sources. That "
            "needs survey data."
        ),
        "pricing": (
            "We hold input prices, not selling prices. A pricing benchmark "
            "needs competitor price lists we do not collect."
        ),
        "risks": (
            "Nothing recent in this trade that reads as a risk or an opening."
        ),
        "expansion": (
            "Only Pakistan has sources behind it today, so we cannot compare "
            "markets. The country table carries the Gulf; the feed does not yet."
        ),
    }.get(dimension, "We hold nothing that answers this.")


def evaluate(
    db: Session,
    user: User,
    idea: str,
    industry_slug: str,
    country_code: str,
    client=None,
) -> Evaluation:
    """Evaluate one idea. Cached per user for a fortnight.

    Cached because an evaluation is expensive, slow, and the same answer
    until the corpus moves -- and because a reader rereading their own
    evaluation should not re-buy it. `llm.cached` is scoped to the user id,
    which is what keeps one business's evaluation off another's screen.
    """
    from app.analysis import llm

    idea = (idea or "").strip()[:MAX_IDEA]
    evidence = retrieve(db, user, industry_slug, country_code)

    if evidence.is_empty:
        # No call. A request that can only answer "we know nothing" nine
        # times is still a request somebody pays for.
        blank = parse(None, evidence)
        blank.idea = idea
        blank.limitation = (
            f"We hold nothing recent on {evidence.industry_label.lower()} in "
            f"{evidence.country_name}. An evaluation needs something to reason "
            "from, so this one would be guesswork."
        )
        return blank

    system = system_prompt(TASK)
    prompt = evidence.as_prompt(idea)

    if client is not None:
        result = client.complete(
            system=system,
            user=prompt,
            purpose=LlmPurpose.ANALYSIS,
            max_tokens=MAX_TOKENS,
        )
        data = result.data if result.ok else None
    else:
        key = llm.prompt_key(
            "startup_evaluation", idea, industry_slug, country_code, prompt
        )
        data = llm.cached(
            db,
            user.id,
            "startup_evaluation",
            key,
            lambda: llm.complete(
                "startup_evaluation",
                system=system,
                user=prompt,
                purpose=LlmPurpose.ANALYSIS,
                max_tokens=MAX_TOKENS,
            ),
        )

    evaluation = parse(data, evidence)
    evaluation.idea = idea
    if data is None:
        evaluation.limitation = (
            "The evaluation could not be completed. Nothing has been made up "
            "in its place."
        )
    log.info(
        "startup evaluation",
        extra={
            "industry": industry_slug,
            "sources": len(evidence.sources),
            "answered": evaluation.answered_count,
        },
    )
    return evaluation

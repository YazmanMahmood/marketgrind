"""Answering a business owner's questions from their own data.

"How are fuel prices affecting my business?" "What are my biggest risks this
month?" "What have my competitors been doing?" The assistant answers those,
and the design decisions that matter are all about what it is *not* allowed
to do.

**It answers from retrieval, never from memory.** Every question triggers a
database read scoped to the asking user, and the model is given those rows and
told to answer from them alone. A question we have no rows for gets "I do not
have anything on that" rather than a plausible paragraph. This is the same
rule the rest of the system lives by, applied to a surface where it is
easiest to break: a chat box invites a general-knowledge answer, and a general-
knowledge answer about Pakistani fuel prices would look exactly like a real
one.

**It cannot reach another company's data.** `retrieve` takes a `user` and
every query it makes is filtered by that user's id. There is no code path that
assembles context for one user and answers for another, and `tests/
test_assistant.py` asserts that every query carries the filter. This is the
brief's multi-tenant rule, and it is enforced in the retrieval layer rather
than in the prompt, because a prompt cannot enforce anything.

**It cites what it used.** Answers name the alerts they drew on, and the page
links them. An assistant that cannot show its sources is a confident voice
with nothing behind it.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.analysis.charter import system_prompt
from app.analysis.groq_client import GroqClient, GroqNotConfigured
from app.business.industries import dependencies_for, industry_by_slug
from app.countries import DEFAULT_CURRENCY, symbol_for
from app.impact.formulas import money_range
from app.logging import get_logger
from app.models.content import Article
from app.models.enums import LlmPurpose, WatchStatus
from app.models.impact import ImpactEstimate
from app.models.matching import Match
from app.models.user import CompanyDevelopment, TrackedCompany, User

log = get_logger("assistant")

#: How far back the assistant looks. A question about "this month" should not
#: be answered from something that happened in August.
WINDOW = dt.timedelta(days=30)

#: How many of each kind of row reach the model. The context assembly layer
#: supplies what the question needs and no more: a larger window costs tokens,
#: slows the answer and buries the relevant row among the rest.
MAX_ALERTS = 12
MAX_ESTIMATES = 8
MAX_DEVELOPMENTS = 8

MAX_TOKENS = 1600

MAX_QUESTION = 500

TASK = """Your task: answer one question from a business owner, using only the \
material supplied below.

Rules for this task specifically:
- Answer only from the supplied business profile, alerts, cost estimates and \
competitor developments. You have no other information about this business or \
about Pakistan today.
- If the supplied material does not answer the question, say so plainly and \
say what you would need. Do not fill the gap from general knowledge.
- Cite the alerts you used by their number, like [3]. Cite nothing you did \
not use, and invent no numbers.
- Rupee figures in the supplied estimates were calculated by the application. \
Quote them as given. Never compute, adjust or total them yourself.
- Three or four sentences. This is an answer, not a briefing note.
- Address the owner as "you".

Return JSON exactly:
{"answer": "...", "used": [1, 2], "confident": true}

Set "confident" to false when you are answering from thin material, and say \
so in the answer too."""


@dataclass
class Context:
    """Everything retrieved for one question. All of it this user's own."""

    user_id: int = 0
    #: What the estimates below are denominated in. The model repeats this
    #: symbol back to the reader, so a literal here would have the assistant
    #: quoting rupees to a business that does not keep its books in them.
    currency: str = DEFAULT_CURRENCY
    profile_text: str = ""
    alerts: list = field(default_factory=list)       # (index, Article, Match)
    estimates: list = field(default_factory=list)    # (Article, ImpactEstimate)
    developments: list = field(default_factory=list)  # (CompanyDevelopment, TrackedCompany)

    @property
    def is_empty(self) -> bool:
        return not (self.alerts or self.estimates or self.developments)

    def as_prompt(self) -> str:
        """The retrieved rows, as the model sees them."""
        parts = [f"THE BUSINESS\n{self.profile_text}"]

        if self.alerts:
            lines = []
            for index, article, match in self.alerts:
                when = (article.published_at or article.fetched_at)
                lines.append(
                    f"[{index}] {when:%d %b} · {article.display_title}"
                    + (f"\n     {article.effective_summary}" if article.effective_summary else "")
                )
            parts.append("RECENT ALERTS\n" + "\n".join(lines))

        if self.estimates:
            symbol = symbol_for(self.currency)
            lines = []
            for article, estimate in self.estimates:
                if estimate.estimated and estimate.impact_low_amount is not None:
                    low, high = float(estimate.impact_low_amount), float(estimate.impact_high_amount)
                    direction = "costs" if low + high > 0 else "saves"
                    smaller, larger = money_range(low, high)
                    lines.append(
                        f"- {article.display_title[:80]}: {direction} roughly "
                        f"{symbol} {smaller:,.0f} to {symbol} {larger:,.0f} a month "
                        f"({estimate.confidence.value if estimate.confidence else 'unrated'} confidence)"
                    )
                elif estimate.unestimable_reason:
                    lines.append(
                        f"- {article.display_title[:80]}: not priced — "
                        f"{estimate.unestimable_reason}"
                    )
            if lines:
                parts.append(
                    "COST ESTIMATES (calculated by the application, not by you)\n"
                    + "\n".join(lines)
                )

        if self.developments:
            lines = [
                f"- {company.name}: {development.headline} "
                f"({development.kind.value}, {development.occurred_on})"
                for development, company in self.developments
            ]
            parts.append("WHAT WATCHED COMPANIES DID\n" + "\n".join(lines))

        return "\n\n".join(parts)


def _profile_text(user: User) -> str:
    profile = user.profile
    if profile is None:
        return "No business profile has been filled in."

    industry = industry_by_slug(profile.industry)
    dependencies = dependencies_for(profile)
    lines = [f"Industry: {industry.label}"]
    if profile.primary_city:
        lines.append(f"Based in: {profile.primary_city}")
    if profile.description:
        lines.append(f"Description: {profile.description[:400]}")
    if dependencies.commodities:
        lines.append("Depends on: " + ", ".join(sorted(dependencies.commodities)[:14]))
    if profile.cost_mix_total:
        lines.append(
            f"Cost split: materials {profile.pct_raw_materials}%, "
            f"fuel and transport {profile.pct_fuel_transport}%, "
            f"energy {profile.pct_energy}%, wages {profile.pct_labour}%"
        )
    return "\n".join(lines)


def retrieve(db: Session, user: User) -> Context:
    """Everything this user's question could be answered from.

    Every query here is filtered by `user.id`. That is the multi-tenant
    guarantee, and it lives in this function rather than in the prompt,
    because there is no wording that stops a model using context it was given.
    The way to keep one company's data out of another company's answer is to
    never put it in the request.
    """
    since = dt.datetime.now(dt.UTC) - WINDOW
    context = Context(
        user_id=user.id,
        currency=(user.profile.currency if user.profile else None) or DEFAULT_CURRENCY,
        profile_text=_profile_text(user),
    )

    rows = db.execute(
        select(Match, Article)
        .join(Article, Article.id == Match.article_id)
        .where(Match.user_id == user.id, Match.matched_at >= since)
        .order_by(Article.published_at.desc().nullslast())
        .limit(MAX_ALERTS)
    ).all()
    context.alerts = [
        (index, article, match) for index, (match, article) in enumerate(rows, start=1)
    ]

    context.estimates = list(
        db.execute(
            select(Article, ImpactEstimate)
            .join(ImpactEstimate, ImpactEstimate.article_id == Article.id)
            .where(
                ImpactEstimate.user_id == user.id,
                ImpactEstimate.created_at >= since,
            )
            .order_by(ImpactEstimate.impact_high_amount.desc().nullslast())
            .limit(MAX_ESTIMATES)
        ).all()
    )

    context.developments = list(
        db.execute(
            select(CompanyDevelopment, TrackedCompany)
            .join(TrackedCompany, TrackedCompany.id == CompanyDevelopment.tracked_company_id)
            .where(
                TrackedCompany.user_id == user.id,
                TrackedCompany.status == WatchStatus.CONFIRMED,
            )
            .order_by(desc(CompanyDevelopment.occurred_on))
            .limit(MAX_DEVELOPMENTS)
        ).all()
    )
    return context


@dataclass
class Answer:
    """What the assistant said, and what it used to say it."""

    text: str = ""
    used: list[int] = field(default_factory=list)
    confident: bool = True
    #: The articles behind the citations, so the page can link them.
    sources: list = field(default_factory=list)
    error: str = ""

    @property
    def ok(self) -> bool:
        return bool(self.text) and not self.error


def parse(payload: dict | None, context: Context) -> Answer:
    """Validate a reply, and resolve its citations to real alerts.

    A citation the model invented -- [9] when seven alerts were supplied --
    is dropped rather than shown as a broken link. The answer text keeps the
    marker; the page simply has nothing to link it to, which is honest about
    what happened.
    """
    if not isinstance(payload, dict):
        return Answer(error="The assistant did not answer in a usable form.")

    text = str(payload.get("answer") or "").strip()
    if not text:
        return Answer(error="The assistant did not answer in a usable form.")

    by_index = {index: article for index, article, _ in context.alerts}
    used: list[int] = []
    for raw in payload.get("used") or []:
        try:
            index = int(raw)
        except (TypeError, ValueError):
            continue
        if index in by_index and index not in used:
            used.append(index)

    return Answer(
        text=text[:2000],
        used=used,
        confident=bool(payload.get("confident", True)),
        sources=[(index, by_index[index]) for index in used],
    )


def ask(
    db: Session, user: User, question: str, client: GroqClient | None = None
) -> Answer:
    """Answer one question from this user's own data."""
    question = (question or "").strip()[:MAX_QUESTION]
    if len(question) < 4:
        return Answer(error="Ask a question and I will answer it from your alerts.")

    context = retrieve(db, user)
    if context.is_empty:
        # Nothing to answer from. Saying so beats asking the model to improvise.
        return Answer(
            error="I have nothing to work from yet — no alerts, estimates or "
            "competitor developments in the last month. Once some arrive, ask again."
        )

    from app.analysis import llm

    system = system_prompt(TASK)
    prompt = f"{context.as_prompt()}\n\nTHE QUESTION\n{question}"

    # Routed rather than pinned to Groq. §8 puts strategic recommendations on
    # the more capable model, and this is the surface where that shows: the
    # reader has asked about their own position and is waiting on one answer,
    # not on a hundred articles.
    #
    # Deliberately not cached, unlike the other routed tasks. The context is
    # rebuilt from rows that change every collection run, so the prompt
    # rarely repeats and the cache would mostly miss -- and on the occasions
    # it hit, it would answer a question about "this month" out of last
    # fortnight's rows.
    try:
        if client is not None:
            result = client.complete(
                system=system, user=prompt,
                purpose=LlmPurpose.ANALYSIS, max_tokens=MAX_TOKENS,
            )
        else:
            result = llm.complete(
                "assistant_answer",
                country=llm.country_of(user),
                system=system, user=prompt,
                purpose=LlmPurpose.ANALYSIS, max_tokens=MAX_TOKENS,
            )
    except GroqNotConfigured:
        return Answer(error="The assistant is not configured on this deployment.")

    db.add_all(result.log_rows())
    db.commit()

    if not result.ok:
        log.warning(
            "assistant call failed",
            extra={"user_id": user.id, "detail": (result.error or "")[:200]},
        )
        return Answer(error="I could not reach the analysis service just now.")

    return parse(result.data, context)


#: Questions offered on the page, so somebody who does not know what to ask
#: can see what it is for. Each is answerable from rows we actually hold.
SUGGESTED_QUESTIONS = (
    "What are my biggest risks this month?",
    "How are fuel prices affecting my business?",
    "Which of my costs have gone up recently?",
    "What have the companies I watch been doing?",
    "What should I keep an eye on next week?",
)

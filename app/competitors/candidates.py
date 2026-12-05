"""Finding companies we have actually seen, before asking a model to imagine any.

The brief's §4 states the rule and the first version of discovery could not
follow it: *Groq is the analysis engine, not the source of truth. Do not ask
Groq to invent competitor names from memory and present them as verified
businesses.*

The fix is not a better prompt. It is to give the model something real to work
from. This module is that something.

Every company the analysis pipeline has ever extracted from an article is in
`article_companies`, with the article that named it. That is a register of
companies operating in Pakistan, assembled from published reporting, and each
entry carries a link a reader can open. For a business in construction we can
find the companies that appeared in construction stories; for a haulier, the
ones in logistics stories. Those are candidates with evidence.

What the model then does is *classify and rank* them -- direct, indirect,
emerging or substitute, and how well each overlaps with this business. That is
analysis, which is what a model is for.

Only when the register is thin is the model asked to propose names from its
own knowledge, and those arrive marked UNVERIFIED, sort below everything
evidenced, and say so on the page.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.business.industries import dependencies_for
from app.logging import get_logger
from app.models.content import Article, ArticleCompany, ArticleIndustry
from app.models.user import TrackedCompany, User

log = get_logger("competitors")

#: How far back the register reaches. A company named in a Pakistani business
#: article in the last year is a plausible candidate; one last seen in 2019 is
#: a worse suggestion than none.
WINDOW = dt.timedelta(days=365)

#: How many candidates go to the model. Enough to choose from, few enough to
#: keep the request small and the reasoning focused.
MAX_CANDIDATES = 24


@dataclass
class Candidate:
    """A company we have seen named in an article, with that article."""

    name: str
    normalized_name: str
    mentions: int = 0
    #: The industries the model assigned to the articles naming it. Our only
    #: evidence of what sector this company operates in.
    industries: set[str] = field(default_factory=set)
    article_id: int | None = None
    article_title: str = ""
    article_url: str = ""
    source_name: str = ""

    @property
    def is_evidenced(self) -> bool:
        return self.article_id is not None


def _relevant_industry_labels(user: User) -> set[str]:
    """The article-industry labels that count as this business's sector."""
    dependencies = dependencies_for(user.profile)
    return {label.replace(" ", "_") for label in dependencies.labels} | dependencies.labels


def from_corpus(db: Session, user: User, limit: int = MAX_CANDIDATES) -> list[Candidate]:
    """Companies our own articles have named, in this business's sector.

    Ranked by how often they appear. A company named in nine stories about
    cement is a better candidate for a builder than one named once, and the
    count is evidence rather than a guess.

    Companies the user already has -- watched, suggested or rejected -- are
    excluded, so a refresh does not re-propose a name somebody has already
    dismissed.
    """
    since = dt.datetime.now(dt.UTC) - WINDOW
    wanted = _relevant_industry_labels(user)

    known = {
        row.normalized_name
        for row in db.scalars(
            select(TrackedCompany).where(TrackedCompany.user_id == user.id)
        )
    }

    # Companies, how often they were named, and when they were last seen.
    rows = db.execute(
        select(
            ArticleCompany.normalized_name,
            func.min(ArticleCompany.name),
            func.count(ArticleCompany.id),
            func.max(ArticleCompany.article_id),
        )
        .join(Article, Article.id == ArticleCompany.article_id)
        .where(Article.fetched_at >= since)
        .group_by(ArticleCompany.normalized_name)
        .order_by(func.count(ArticleCompany.id).desc())
        .limit(limit * 4)
    ).all()

    candidates: list[Candidate] = []
    for normalized, name, mentions, article_id in rows:
        if not normalized or normalized in known:
            continue

        industries = {
            row.industry.strip().lower()
            for row in db.scalars(
                select(ArticleIndustry)
                .join(ArticleCompany, ArticleCompany.article_id == ArticleIndustry.article_id)
                .where(ArticleCompany.normalized_name == normalized)
            )
            if row.industry
        }

        # A sector match is what makes this a candidate rather than a company
        # that happened to be in the news. Where the article carried no
        # industry label at all we keep it: the model can still judge from the
        # name and the headline, and dropping it would lose real candidates
        # on a corpus this young.
        if industries and wanted and not (industries & wanted):
            continue

        article = db.get(Article, article_id)
        candidates.append(
            Candidate(
                name=name,
                normalized_name=normalized,
                mentions=mentions,
                industries=industries,
                article_id=article.id if article else None,
                article_title=article.display_title if article else "",
                article_url=article.url if article else "",
                source_name=article.source.name if article and article.source else "",
            )
        )
        if len(candidates) >= limit:
            break

    log.info(
        "competitor candidates from corpus",
        extra={"user_id": user.id, "count": len(candidates)},
    )
    return candidates


def describe(candidates: list[Candidate]) -> str:
    """The candidate list as the model sees it.

    Each line carries the headline the company was named in, because that is
    what lets the model judge *what this company does* from evidence rather
    than from memory.
    """
    lines = []
    for index, candidate in enumerate(candidates, start=1):
        sectors = ", ".join(sorted(candidate.industries)[:3]) or "sector not stated"
        lines.append(
            f"[{index}] {candidate.name} — seen in {candidate.mentions} "
            f"article(s); {sectors}"
            + (f'; most recently: "{candidate.article_title[:110]}"' if candidate.article_title else "")
        )
    return "\n".join(lines)

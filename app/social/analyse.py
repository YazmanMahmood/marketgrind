"""Reading what a competitor said about itself, out of what it published.

Step 7 of §5, and the step that turns a list of video titles into "they
announced a second plant at Pezu". Collection put the posts in the database;
this asks a model what is in them and writes the answer down with the words
it was read from still attached.

**This is the one social step that goes to Gemini.** §8 assigns social media
intelligence analysis to it by name, and the work earns it: unlike reading a
development out of a news report -- structured extraction, which is Groq's
job and runs a hundred times a pass -- this one reads a company's own
promotional writing and has to tell an announcement from an advertisement.
It runs once per competitor rather than once per post, so the per-call cost
is affordable in a way the per-article path never would be.

**A company's own post is first-party and promotional.** That is worth
saying twice, because it is the failure this module is most likely to have.
A press post is excellent evidence that a product was launched and poor
evidence that the launch went well, and the model is told so. Even a
REPORTED finding here means *they said this*, never *this is so*, and the
interface has to carry that distinction through to the reader.

**The posts are read together, one call per company.** A campaign is three
uploads in a fortnight, and a model shown each upload alone cannot see one.
But every finding still names the single post it was read from, and the
quoted evidence is checked against *that* post rather than against the
batch -- so the grouping buys context without loosening what counts as proof.

**Nothing is stored that the post does not say.** `parse` drops any finding
whose quoted words are not in the post it claims to come from: the same
guarantee `app/competitors/timeline.py` gives for articles and
`app/analysis/verify.py` gives for figures. A model that paraphrases loses
the finding, and that is the intended trade.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.analysis.charter import system_prompt
from app.logging import get_logger
from app.models.base import utcnow
from app.models.enums import DevelopmentKind, LlmPurpose, Verification
from app.models.social import CompanySocialProfile, SocialFinding, SocialPost
from app.models.user import TrackedCompany

log = get_logger("social")

#: How many posts one call reads. Enough to see a campaign across a fortnight
#: of uploads; small enough that the request stays affordable and the model's
#: attention is not spread over a year of back-catalogue.
MAX_POSTS = 25

#: Per post. A YouTube description runs long and is mostly links, hashtags
#: and a standing boilerplate footer; the announcement is at the top.
MAX_POST_CHARS = 1200

MAX_TOKENS = 2000

TASK = """Your task: report what these posts say the company did or announced.

You are reading posts the company published on its own channels. That means:
- They are first-party and promotional. They are good evidence that the \
company SAID something, and weak evidence that it is true or that it went \
well. Never write a finding as though a neutral party had confirmed it.
- Most posts are not announcements. Advertisements, festival greetings, \
recruitment-brand filler, re-posts of old material and general brand videos \
contain no finding at all. An empty list is the normal result for a channel \
that has simply been posting.

Rules for this task specifically:
- "post" must be the number of the post the finding comes from, exactly as \
numbered below. One post per finding.
- "evidence" must be text copied verbatim from THAT post's title or body. If \
you cannot copy words that support the finding, do not report it.
- "headline" is your own one-line summary, under 120 characters. Never the \
company's own marketing wording, which is written to be repeated.
- Set "verification" to "reported" when the post states it plainly. Use \
"assessed" when you are reading it from how the post is written rather than \
from what it says, and keep those few.
- Do not report follower counts, view counts, engagement or how well a post \
performed. Those are measured elsewhere and are not your task.
- Do not report the company's size, market share, revenue or valuation.
- Do not infer a trend across posts. Report what each post says.

kind must be one of: project | expansion | product | pricing | hiring | \
partnership | financial | regulatory | campaign | positioning | other

Use "campaign" for a promotion, offer, discount or marketing push, and \
"positioning" for a stated change in who the company is for.

Return JSON exactly:
{"findings": [{"post": 1, "kind": "...", "headline": "...", \
"evidence": "...", "location": "...", "verification": "reported|assessed"}]}"""


@dataclass
class Finding:
    """One thing a company said about itself, before it is written down."""

    post: SocialPost
    kind: DevelopmentKind
    headline: str
    evidence: str
    location: str = ""
    verification: Verification = Verification.REPORTED


@dataclass
class Report:
    """What one analysis pass did, and what it could not do."""

    posts_read: int = 0
    findings: int = 0
    stored: int = 0
    #: Why nothing was analysed, in words a reader can act on. Empty when the
    #: pass ran. Not an error: a competitor with no collected posts is the
    #: ordinary case while four of the five platforms forbid collection.
    limitation: str = ""


def _normalise(text: str) -> str:
    """For comparing quoted words with the post they should be in."""
    return " ".join((text or "").lower().split())


def _post_text(post: SocialPost) -> str:
    """What the model is shown, and what evidence is checked against.

    Title and body together, because a YouTube upload puts the announcement
    in the title and the detail in the description, and a finding may
    legitimately quote either.
    """
    parts = [post.title or "", (post.body or "")[:MAX_POST_CHARS]]
    return "\n".join(part for part in parts if part)


def unanalysed(
    db: Session, company: TrackedCompany, limit: int = MAX_POSTS
) -> list[SocialPost]:
    """This company's collected posts that no pass has read yet, newest first.

    `analysed_at` is what stops a second pass paying to reason about the same
    upload twice. It is set whether or not the post yielded a finding --
    "nothing here" is an answer, and re-buying it every night would be the
    expensive kind of thoroughness.
    """
    return list(
        db.scalars(
            select(SocialPost)
            .join(CompanySocialProfile)
            .where(
                CompanySocialProfile.tracked_company_id == company.id,
                SocialPost.analysed_at.is_(None),
            )
            .order_by(SocialPost.published_at.desc().nullslast())
            .limit(limit)
        )
    )


def parse(payload: dict | None, posts: list[SocialPost]) -> list[Finding]:
    """Validate a reply, and drop anything its own post does not support.

    Three checks: the post number has to name a post that was actually sent,
    the finding has to be long enough to mean something, and the quoted words
    have to appear in that post.

    The last is the one that matters. A finding whose evidence is not in the
    post is a finding the model composed, and storing it would put a sentence
    under a link that does not contain it -- which is worse than showing
    nothing, because it looks checked.
    """
    if not isinstance(payload, dict):
        return []

    by_number = {index: post for index, post in enumerate(posts, start=1)}
    out: list[Finding] = []

    for raw in payload.get("findings") or []:
        if not isinstance(raw, dict):
            continue

        # Whole numbers only. `int(1.5)` is 1 and `int(2.9)` is 2, so
        # coercing would quietly attribute a finding to the post below the
        # one the model meant -- and the evidence check cannot catch that
        # whenever two posts share a phrase, which on one company's channel
        # they routinely do.
        number = raw.get("post")
        if isinstance(number, bool) or not isinstance(number, int):
            if isinstance(number, str) and number.strip().isdigit():
                number = int(number)
            else:
                continue
        post = by_number.get(number)
        if post is None:
            log.info("social finding dropped: no such post", extra={"post": number})
            continue

        headline = str(raw.get("headline") or "").strip()
        evidence = str(raw.get("evidence") or "").strip()
        if len(headline) < 8 or len(evidence) < 12:
            continue

        # The words have to be in the post this finding names -- not in some
        # other post of the same batch. Compared on a normalised form, because
        # the model reproduces spacing, emoji and quote marks loosely and a
        # strict match would throw away honest evidence.
        if _normalise(evidence) not in _normalise(_post_text(post)):
            log.info(
                "social finding dropped: evidence not in the post",
                extra={"headline": headline[:80], "post_id": post.id},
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

        out.append(
            Finding(
                post=post,
                kind=kind,
                headline=headline[:300],
                evidence=evidence[:2000],
                location=str(raw.get("location") or "").strip()[:120],
                verification=verification,
            )
        )
    return out


def _prompt(company: TrackedCompany, posts: list[SocialPost]) -> str:
    lines = [f"Company: {company.name}", ""]
    for index, post in enumerate(posts, start=1):
        platform = post.profile.platform.value if post.profile else "unknown"
        published = (
            post.published_at.date().isoformat() if post.published_at else "undated"
        )
        lines.append(f"--- Post {index} ({platform}, {published}) ---")
        lines.append(_post_text(post) or "(no text)")
        lines.append("")
    return "\n".join(lines)


def analyse(
    db: Session,
    company: TrackedCompany,
    posts: list[SocialPost],
    client=None,
) -> list[Finding] | None:
    """Ask what these posts say this company did. Stores nothing.

    A deep task, and the only one in the social engine. See the module
    docstring for why this call is worth Gemini's latency when
    `competitor_development` is not.

    Returns None when the model did not answer, and a list -- often empty
    -- when it did. The two used to look the same, and `for_company` could
    not tell "nothing in these posts" from "Gemini was rate-limited", so it
    stamped the posts as analysed either way and a company's posts were
    lost to one bad minute.
    """
    from app.analysis import llm

    if not posts:
        return []

    system = system_prompt(TASK)
    prompt = _prompt(company, posts)

    if client is not None:
        result = client.complete(
            system=system,
            user=prompt,
            purpose=LlmPurpose.ANALYSIS,
            max_tokens=MAX_TOKENS,
        )
    else:
        result = llm.complete(
            "social_intelligence",
            system=system,
            user=prompt,
            purpose=LlmPurpose.ANALYSIS,
            max_tokens=MAX_TOKENS,
        )
    # No article behind this call, which `to_log` already allows. The row is
    # written either way, so the admin cost page shows social analysis rather
    # than leaving somebody to wonder where the Gemini spend went.
    db.add_all(result.log_rows())

    if not result.ok:
        return None
    return parse(result.data, posts)


def store(db: Session, company: TrackedCompany, findings: list[Finding]) -> int:
    """Write findings, one per post per kind. Returns how many are new.

    The unique constraint is what makes re-analysis safe. `occurred_on` comes
    from the post's own publication date rather than from anything the model
    said: asking a model for a date it was not given is how a timeline fills
    up with today.
    """
    from sqlalchemy.dialects.postgresql import insert

    written = 0
    for finding in findings:
        published = finding.post.published_at
        # RETURNING rather than rowcount. On an INSERT ... ON CONFLICT DO
        # NOTHING the driver may report -1 for "unknown"; counting the rows
        # that actually came back cannot be ambiguous.
        stored = db.execute(
            insert(SocialFinding)
            .values(
                tracked_company_id=company.id,
                social_post_id=finding.post.id,
                kind=finding.kind,
                verification=finding.verification,
                headline=finding.headline,
                evidence=finding.evidence or None,
                location=finding.location or None,
                occurred_on=published.date() if published else None,
            )
            .on_conflict_do_nothing(constraint="uq_social_finding_scope")
            .returning(SocialFinding.id)
        ).scalar_one_or_none()
        if stored is not None:
            written += 1
    return written


def for_company(db: Session, company: TrackedCompany, client=None) -> Report:
    """Read this company's unanalysed posts and write down what they say."""
    report = Report()

    posts = unanalysed(db, company)
    if not posts:
        report.limitation = (
            "Nothing new to read. Either no posts have been collected for "
            "this company, or every one of them has already been analysed."
        )
        return report

    findings = analyse(db, company, posts, client=client)
    if findings is None:
        # Nothing was read, so nothing is marked. The posts stay unanalysed
        # and the next pass picks them up; only the log rows for the failed
        # call are kept, so the admin cost page shows what happened.
        db.commit()
        report.limitation = (
            "The model did not answer, so these posts were not read. They are "
            "kept for the next pass."
        )
        log.warning(
            "social analysis skipped: the model did not answer",
            extra={"company": company.name, "posts": len(posts)},
        )
        return report

    report.posts_read = len(posts)
    report.findings = len(findings)
    report.stored = store(db, company, findings)

    # Marked whether or not they yielded anything -- see `unanalysed`.
    now = utcnow()
    for post in posts:
        post.analysed_at = now
    db.commit()

    log.info(
        "social analysis finished",
        extra={
            "company": company.name,
            "posts": report.posts_read,
            "stored": report.stored,
        },
    )
    return report


def recent(
    db: Session, company: TrackedCompany, limit: int = 20
) -> list[SocialFinding]:
    """What this company has been saying about itself, newest first.

    The post and its profile are loaded with the findings, not after them.
    Rendering one finding reaches through both -- for the link a reader opens
    and for the platform it was said on -- so lazy loading would turn one
    page load into forty-one queries, and the competitors page shows this for
    every confirmed competitor at once.
    """
    return list(
        db.scalars(
            select(SocialFinding)
            .where(SocialFinding.tracked_company_id == company.id)
            .options(
                joinedload(SocialFinding.post).joinedload(SocialPost.profile)
            )
            .order_by(
                SocialFinding.occurred_on.desc().nullslast(),
                SocialFinding.id.desc(),
            )
            .limit(limit)
        )
    )

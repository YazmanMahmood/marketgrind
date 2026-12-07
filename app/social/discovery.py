"""Finding a company's social accounts, and proving they are its own.

§5 asks for four things before anything is collected: identify the company's
official website, discover its public pages, validate that each genuinely
belongs to it, and store the verified references. This module is those four,
and the second and third turn out to be the same step.

**The company's own website is the only authority we trust.** A link from
luckycement.com to facebook.com/LuckyCementLtd is the company stating, in
public and on its own letterhead, that the account is theirs. That is better
evidence than anything we could infer, and getting it costs one polite GET of
a page that is already published for the public to read.

The alternative was to search each platform for the company's name and pick
the best-looking result. That approach fails the brief twice over. It means
touching platforms whose terms forbid automated access, and it produces
guesses: a name search for "Pak Steel" returns fan pages, dealers, defunct
accounts and a dozen firms with similar names, and attaching the wrong one
puts a stranger's posts into somebody's competitor report. A confident wrong
answer is the specific failure this product exists not to produce.

So the rule is narrow and holds everywhere: **no website, no verified
accounts.** When we have no site for a company we record that we could not
check, rather than going looking elsewhere. `limitation()` is what the
interface prints.

**Nothing here touches a social platform.** Not one request leaves for
facebook.com. We read one page on the company's own domain, honouring
robots.txt and the per-domain delay the collector already enforces, and we
read links out of it. Whether anything may later be *collected* from a
verified page is a separate question with a different answer per platform,
and `platforms.py` holds it.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.logging import get_logger
from app.models.enums import SocialVerification
from app.models.social import CompanySocialProfile
from app.models.user import TrackedCompany
from app.social import platforms
from app.sources.normalize import normalize_company

log = get_logger("social")

#: Pages worth reading. A homepage carries the icons in its header or footer
#: and is enough almost every time; the others are where a site that keeps
#: them off the front page tends to put them. Tried in order, and we stop at
#: the first page that yields anything, so the usual cost is one request.
CANDIDATE_PATHS = ("/", "/contact", "/contact-us", "/about", "/about-us")

#: How confident we are that a declared account is the company's. High, not
#: certain: a site can link a parent company's account, or a page can be
#: stale. It is one number the interface can sort on, not a probability.
DECLARED_CONFIDENCE = 0.95

#: `href="..."` in anything that calls itself HTML. Deliberately cruder than
#: a parser: we want every link on the page, including ones inside markup
#: too broken for BeautifulSoup to keep.
_HREF = re.compile(r"""href\s*=\s*["']([^"']+)["']""", re.IGNORECASE)


@dataclass
class Found:
    """One account discovered on a company's own site."""

    platform: platforms.Platform
    handle: str
    url: str
    #: The page of theirs that linked it.
    evidence_url: str

    @property
    def note(self) -> str:
        return f"Linked from the company's own website at {self.evidence_url}"


@dataclass
class Outcome:
    """What a discovery run found, and what it could not do.

    `limitation` is not an error. A company with no website on file is a
    perfectly ordinary state, and saying so plainly is what §5 asks for in
    place of going to look somewhere we should not.
    """

    found: list[Found]
    limitation: str = ""
    pages_read: int = 0

    @property
    def ok(self) -> bool:
        return not self.limitation


def website_of(company: TrackedCompany) -> str | None:
    """The company's official site, as far as we know it.

    Their own `website` field first. Failing that, nothing -- an article's
    URL is the *publisher's* domain, not the company's, and treating a
    Business Recorder link as a company's homepage would attribute that
    newspaper's social accounts to every company it has ever named.
    """
    site = (company.website or "").strip()
    if not site:
        return None
    if not site.startswith(("http://", "https://")):
        site = f"https://{site}"
    parts = urlsplit(site)
    if not parts.hostname:
        return None
    return site


def links_in(html: str, base_url: str) -> list[str]:
    """Every absolute link on a page, in the order they appear."""
    out: list[str] = []
    seen: set[str] = set()
    for href in _HREF.findall(html or ""):
        href = href.strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        absolute = urljoin(base_url, href)
        if absolute not in seen:
            seen.add(absolute)
            out.append(absolute)
    return out


def accounts_in(html: str, page_url: str) -> list[Found]:
    """The social accounts a page links to, deduplicated.

    One per platform per handle. A header and a footer that both link the
    same Facebook page are one account, and a site that links two different
    X accounts gets both -- choosing between them is not ours to do.
    """
    found: list[Found] = []
    seen: set[tuple[str, str]] = set()
    for url in links_in(html, page_url):
        parsed = platforms.parse(url)
        if parsed is None:
            continue
        platform, handle = parsed
        key = (platform.key.value, handle.lower())
        if key in seen:
            continue
        seen.add(key)
        found.append(
            Found(
                platform=platform,
                handle=handle,
                url=platforms.canonical_url(platform, handle),
                evidence_url=page_url,
            )
        )
    return found


def discover(company: TrackedCompany, client=None) -> Outcome:
    """Read a company's own site and return the accounts it declares.

    Touches no database and no platform. Fetches at most a handful of pages
    on one domain, politely, stopping at the first that yields anything.
    """
    site = website_of(company)
    if site is None:
        return Outcome(
            found=[],
            limitation=(
                "We have no website for this company, and a social account is "
                "only verified here when the company's own site links to it. "
                "Add their website and we will check."
            ),
        )

    if client is None:
        from app.sources.http import PoliteClient

        client = PoliteClient()

    pages = 0
    for path in CANDIDATE_PATHS:
        result = client.get(urljoin(site, path))
        pages += 1

        if getattr(result, "disallowed", False):
            # robots.txt said no. Not a failure and not retryable, and
            # certainly not a reason to go looking on a platform instead.
            return Outcome(
                found=[],
                limitation=(
                    "This company's website asks automated readers not to "
                    "fetch it, so we have not. Nothing is collected from it."
                ),
                pages_read=pages,
            )

        if not getattr(result, "ok", False):
            continue

        accounts = accounts_in(result.text, result.url)
        if accounts:
            log.info(
                "social accounts discovered",
                extra={
                    "company": company.name,
                    "page": result.url,
                    "count": len(accounts),
                },
            )
            return Outcome(found=accounts, pages_read=pages)

    return Outcome(
        found=[],
        limitation=(
            "We read this company's website and found no social accounts "
            "linked from it. Nothing was searched for elsewhere."
        ),
        pages_read=pages,
    )


def store(db: Session, company: TrackedCompany, outcome: Outcome) -> int:
    """Write what was found. Returns how many rows are new.

    An account already on file has its evidence refreshed rather than being
    added again: seeing the same link today is a stronger claim than having
    seen it once, and `verified_at` is how the interface can say when we
    last checked.

    A row somebody has rejected stays rejected. Finding the link again is
    not an argument -- they looked at the page and said it was not theirs,
    and re-verifying it would be the product telling a person they are
    wrong about their own market.
    """
    if not outcome.found:
        return 0

    now = dt.datetime.now(dt.UTC)
    existing = {
        (row.platform.value, row.handle.lower()): row
        for row in db.scalars(
            select(CompanySocialProfile).where(
                CompanySocialProfile.tracked_company_id == company.id
            )
        )
    }

    added = 0
    for item in outcome.found:
        key = (item.platform.key.value, item.handle.lower())
        row = existing.get(key)

        if row is not None:
            if row.verification is SocialVerification.REJECTED:
                continue
            row.verification = SocialVerification.DECLARED
            row.evidence_url = item.evidence_url
            row.evidence_note = item.note
            row.confidence = DECLARED_CONFIDENCE
            row.verified_at = now
            continue

        db.add(
            CompanySocialProfile(
                tracked_company_id=company.id,
                platform=item.platform.key,
                handle=item.handle[:120],
                url=item.url,
                verification=SocialVerification.DECLARED,
                evidence_url=item.evidence_url,
                evidence_note=item.note,
                confidence=DECLARED_CONFIDENCE,
                discovered_at=now,
                verified_at=now,
            )
        )
        added += 1

    db.commit()
    return added


def refresh(db: Session, company: TrackedCompany, client=None) -> Outcome:
    """Discover and store in one step."""
    outcome = discover(company, client)
    if outcome.found:
        store(db, company, outcome)
    return outcome


def for_company(db: Session, company: TrackedCompany) -> list[CompanySocialProfile]:
    """One company's accounts, verified first."""
    return list(
        db.scalars(
            select(CompanySocialProfile)
            .where(CompanySocialProfile.tracked_company_id == company.id)
            .where(CompanySocialProfile.verification != SocialVerification.REJECTED)
            .order_by(CompanySocialProfile.platform)
        )
    )


def limitation(profile: CompanySocialProfile) -> str:
    """Why a verified account still has nothing behind it, in plain words.

    Four of the five platforms have no lawful way to read another company's
    page. Saying so beside the account is the honest version of an empty
    panel, and it is what §5 asks for in place of quietly doing it anyway.
    """
    return platforms.by_key(profile.platform).collection


def looks_like(company: TrackedCompany, handle: str) -> bool:
    """Whether a handle resembles the company's name.

    A corroborating signal only, and never the basis for verification. It is
    the exact reasoning a name search would rely on, and it is wrong often
    enough -- "lucky" matches Lucky Cement, Lucky Motor and a hundred
    unrelated accounts -- that it may support evidence and never replace it.
    """
    normalised = normalize_company(company.name).replace(" ", "")
    simplified = re.sub(r"[^a-z0-9]", "", handle.lower())
    if not normalised or not simplified:
        return False
    return normalised in simplified or simplified in normalised

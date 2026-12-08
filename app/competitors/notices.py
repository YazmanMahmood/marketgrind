"""What a competitor says on its own front page.

The gap this fills, in the words of the companies that showed it up:

    "Deliveries may be affected due to foggy conditions in the central and
    northern regions of Pakistan."              -- a national courier, banner

    "Due to some operational challenges in the following cities. You are
    requested to please don't push orders till further notice: Mirpur Azad
    Kashmir, Rawalakot, Kotli, Muzaffarabad, Bagh ..."
                                                 -- another courier, modal

To a rival courier the second is the most actionable thing published about
that company all week: fourteen towns a competitor has stopped serving, said
by the competitor, hours before a newspaper would carry it and most likely
before none ever does. Nothing here could see it. Newsroom collection reads
press feeds, social collection reads a platform API, and a homepage banner
is neither.

**Their words, never ours.** No model writes a notice. We fetch the page
they publish in order to be read, take the notice as it stands, and keep the
link. A reader sees what the company said and can check it.

**Fetched exactly as politely as everything else.** Through `PoliteClient`,
which obeys robots.txt, throttles per domain and identifies itself. A site
that disallows us is not read -- reported, like every other limitation here,
rather than worked around.

**Structure first, keywords second.** Candidates come from the markup a site
uses to mark something as an announcement -- a class, a role, a banner --
and are kept only if they then read like an operational notice. The order
matters: starting from keywords would turn every page carrying the word
"delay" into a disruption, and most of those are describing a policy.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.logging import get_logger
from app.models.user import CompanyNotice, TrackedCompany
from app.sources.http import PoliteClient

log = get_logger("notices")

#: Shortest and longest a notice can be.
#:
#: Below the floor it is a label -- "Alert", "Dismiss", "New" -- and carries
#: nothing. Above the ceiling it is not a banner at all but a page we have
#: mistaken for one, and storing it would put an article's worth of text
#: under a heading that promises one line.
MIN_LENGTH = 40
MAX_LENGTH = 1200

#: Markup that means "this is an announcement". Taken from the attributes a
#: site chooses, which is a better signal than any wording: a developer who
#: writes class="alert-banner" has already told us what the block is for.
MARKERS = (
    "alert",
    "announce",
    "banner",
    "notice",
    "notification",
    "marquee",
    "ticker",
    "advisory",
    "popup",
    "modal",
    "toast",
)

#: What an operational notice is about. Applied *after* the structural pass,
#: never instead of it -- see the module docstring.
OPERATIONAL = (
    "affected",
    "closed",
    "closure",
    "delay",
    "disrupt",
    "fog",
    "flood",
    "halt",
    "not accepting",
    "operational",
    "postpon",
    "protest",
    "resume",
    "strike",
    "suspend",
    "temporarily",
    "till further notice",
    "unavailable",
    "weather",
)

#: On half the couriers' sites in the country, and never a disruption.
#:
#: Kept out by name because anti-fraud wording -- "never asks", "beware" --
#: sits in exactly the same banner markup and reads as operational to any
#: keyword test. A feed that cries wolf about phishing advice is a feed
#: somebody stops opening.
NOT_OPERATIONAL = (
    "fake call",
    "fraud",
    "otp",
    "phishing",
    "never asks",
    "never ask",
    "beware",
    "scam",
    "cookie",
    "privacy policy",
)

_TAG = re.compile(r"<[^>]+>")
_SCRIPTS = re.compile(r"<(script|style|noscript)\b.*?</\1>", re.S | re.I)
_SPACE = re.compile(r"\s+")

#: An element whose opening tag mentions one of MARKERS, and its contents.
_BLOCK = re.compile(
    r"<(div|section|aside|p|span|marquee|dialog)\b([^>]*)>(.*?)</\1>", re.S | re.I
)


@dataclass
class Notice:
    """One notice, as the company published it."""

    text: str
    url: str

    @property
    def fingerprint(self) -> str:
        """A hash of the normalised wording.

        Normalised, because a banner re-rendered with different whitespace or
        casing on Tuesday is the same notice as Monday's, and storing it
        twice would report a disruption that began twice.
        """
        basis = _SPACE.sub(" ", self.text.lower()).strip()
        return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:64]


def extract(html: str, url: str) -> list[Notice]:
    """Notices on this page, in their own words.

    Pure, so the judgement about what counts as a notice can be tested
    against real markup without going near a network.
    """
    if not html:
        return []

    body = _SCRIPTS.sub(" ", html)
    found: list[Notice] = []
    seen: set[str] = set()

    for match in _BLOCK.finditer(body):
        attributes = (match.group(2) or "").lower()
        if not any(marker in attributes for marker in MARKERS):
            continue

        text = _readable(match.group(3))
        if not _is_operational(text):
            continue

        notice = Notice(text=text, url=url)
        if notice.fingerprint in seen:
            continue
        seen.add(notice.fingerprint)
        found.append(notice)

    return found


def _readable(fragment: str) -> str:
    """Markup into the sentence a person would read off the screen."""
    text = _TAG.sub(" ", fragment)
    for entity, char in (
        ("&nbsp;", " "),
        ("&amp;", "&"),
        ("&#39;", "'"),
        ("&rsquo;", "'"),
        ("&quot;", '"'),
    ):
        text = text.replace(entity, char)
    return _SPACE.sub(" ", text).strip()


def _is_operational(text: str) -> bool:
    """Whether this reads like a disruption rather than furniture."""
    if not (MIN_LENGTH <= len(text) <= MAX_LENGTH):
        return False

    lowered = text.lower()
    if any(phrase in lowered for phrase in NOT_OPERATIONAL):
        return False
    return any(word in lowered for word in OPERATIONAL)


@dataclass
class Reading:
    """One pass over one company's homepage.

    `limitation` is empty on a clean read and a sentence otherwise. Four
    outcomes look identical from an empty list, and they are not the same
    thing at all:

      no website on file    a gap in what we hold, fixable by typing a URL
      we were refused       their robots.txt, or the site was down
      a JavaScript shell    fetched fine, but the page carries no text --
                            the notice is drawn by script after load
      nothing posted        read properly, and they are saying nothing

    The third is the one that would otherwise be mistaken for the fourth,
    and they call for opposite responses: one is a product that cannot see,
    the other is a competitor having a quiet week.
    """

    notices: list[Notice]
    limitation: str = ""


#: Below this much visible text, a page is a shell rather than a page.
#:
#: A client-rendered site answers 200 with a few hundred bytes of script
#: tags and an empty <div id="root">. Everything a reader sees arrives
#: afterwards, from JavaScript we do not run -- so "no notice found" means
#: "we did not see the page", and saying the first would be a lie by
#: omission. One of the national couriers is built exactly this way.
MIN_VISIBLE_TEXT = 500


def collect(company: TrackedCompany, client: PoliteClient | None = None) -> Reading:
    """Read one company's homepage. Never raises."""
    if not company.website:
        return Reading([], "No website on file for them, so there is nothing to read.")

    client = client or PoliteClient()
    result = client.get(company.website)

    if not getattr(result, "ok", False) or not getattr(result, "text", ""):
        why = str(getattr(result, "error", "")) or "the site did not answer"
        log.info("notice page unavailable", extra={"company": company.name, "why": why})
        return Reading([], f"Their site could not be read: {why}.")

    html = result.text
    if len(_readable(_SCRIPTS.sub(" ", html))) < MIN_VISIBLE_TEXT:
        return Reading(
            [],
            "Their site draws its pages with JavaScript, so what we fetch is "
            "an empty shell. Anything they post there is invisible to us "
            "until we render the page rather than just read it.",
        )

    return Reading(extract(html, company.website))


def store(db: Session, company: TrackedCompany, notices: list[Notice]) -> tuple[int, int]:
    """Record what is up now. Returns (new, still showing).

    Three things happen here and the third is the one worth noticing:

      a notice we have not seen      stored, with first_seen_at
      a notice we have seen          `last_seen_at` moved forward
      a notice we no longer see      `gone_at` set

    The third is why this does not simply skip what it has seen before. A
    disruption that has ended is information -- a competitor back on their
    feet is as worth knowing as one that is down -- and the only way to learn
    that from a banner is to notice the banner has gone.
    """
    now = dt.datetime.now(dt.UTC)
    existing = {
        row.fingerprint: row
        for row in db.scalars(
            select(CompanyNotice).where(CompanyNotice.tracked_company_id == company.id)
        )
    }

    new = 0
    for notice in notices:
        row = existing.get(notice.fingerprint)
        if row is None:
            db.add(
                CompanyNotice(
                    tracked_company_id=company.id,
                    url=notice.url,
                    text=notice.text[:MAX_LENGTH],
                    fingerprint=notice.fingerprint,
                    first_seen_at=now,
                    last_seen_at=now,
                )
            )
            new += 1
            continue

        row.last_seen_at = now
        # Back up after being gone. Rare, and the honest reading is that the
        # condition returned rather than that it never ended.
        row.gone_at = None

    showing = {notice.fingerprint for notice in notices}
    for fingerprint, row in existing.items():
        if fingerprint not in showing and row.gone_at is None:
            row.gone_at = now

    db.commit()
    return new, len(notices)


def recent_for_company(
    db: Session, company: TrackedCompany, limit: int = 10
) -> list[CompanyNotice]:
    """What this company is saying now, and what it said recently.

    Still-showing first, then the most recently taken down. A reader opening
    a competitor wants today's disruption above last month's.
    """
    return list(
        db.scalars(
            select(CompanyNotice)
            .where(CompanyNotice.tracked_company_id == company.id)
            .order_by(
                CompanyNotice.gone_at.is_(None).desc(),
                CompanyNotice.last_seen_at.desc(),
            )
            .limit(limit)
        )
    )

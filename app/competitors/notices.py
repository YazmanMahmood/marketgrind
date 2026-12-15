"""What a competitor says on its own pages.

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
from urllib.parse import urljoin, urlparse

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
# Bounded: an unclosed <script> on a large page made `.*?` scan to the end
# of the document from every start tag, which is quadratic in a worker thread.
_SCRIPTS = re.compile(r"<(script|style|noscript)\b.{0,200000}?</\1>", re.S | re.I)
_SPACE = re.compile(r"\s+")

#: Markup a developer switched off.
#:
#: A banner inside <!-- --> is one somebody took down without deleting it, and
#: quoting it would put words in a competitor's mouth that they are no longer
#: saying. That is the worst thing this module can do: once stored, a notice
#: lifted out of a comment is indistinguishable from one they are really
#: showing. Both couriers this was tested against carry commented-out banner
#: markup, so this is not a hypothetical.
#:
#: Stripped *after* scripts and never before. `var open = "<!--";` inside a
#: script would otherwise swallow every byte up to the page's next real
#: comment -- taking any live banner between the two with it.
_COMMENT = re.compile(r"<!--.{0,50000}?-->", re.S)

#: A link, and the words a reader clicks on.
_ANCHOR = re.compile(r"<a\b([^>]*)>(.{0,5000}?)</a>", re.S | re.I)
_HREF = re.compile(r"""href\s*=\s*["']([^"']+)["']""", re.I)

#: A link that leads to where a company keeps its announcements.
#:
#: Leopards posts nothing on its homepage and everything on /service_alerts,
#: linked from the header of every page. Reading only the homepage would show
#: a national courier that never once has a disruption, which is a more
#: confident way to be wrong than saying nothing at all.
NOTICE_PAGE = (
    "service alert",
    "service-alert",
    "service_alert",
    "servicealert",
    "announcement",
    "advisory",
    "advisories",
    "disruption",
    "customer notice",
    "public notice",
)

#: Links that read like the list above and never lead anywhere operational.
#:
#: "Privacy notice" and "legal notice" are the whole reason the bare word
#: "notice" is not in NOTICE_PAGE: every site in the country has one in the
#: footer, and following it would spend the one extra fetch we allow on a
#: page that cannot contain a disruption.
NOT_A_NOTICE_PAGE = (
    "privacy",
    "legal",
    "cookie",
    "terms",
    "copyright",
    "career",
    "job",
    "vacancy",
    "tender",
    "procurement",
)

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


def _strip_noise(html: str) -> str:
    """Markup with the parts no reader ever sees taken out."""
    return _COMMENT.sub(" ", _SCRIPTS.sub(" ", html))


def visible_text(html: str) -> str:
    """What a person would read off the page, with nothing else counted."""
    return _readable(_strip_noise(html))


def alerts_page(html: str, base: str) -> str:
    """The page this site keeps its alerts on, if it links to one.

    Same host only, and at most one. Following a link off-site would mean
    fetching whatever a competitor's page happens to point at, which is not
    something a reader asked us to do.
    """
    host = urlparse(base).netloc.lower()

    for match in _ANCHOR.finditer(_strip_noise(html)):
        href = _HREF.search(match.group(1) or "")
        if not href:
            continue

        target = href.group(1).strip()
        basis = f"{target} {_readable(match.group(2))}".lower()
        if any(bad in basis for bad in NOT_A_NOTICE_PAGE):
            continue
        if not any(word in basis for word in NOTICE_PAGE):
            continue

        resolved = urljoin(base, target)
        parsed = urlparse(resolved)
        if parsed.scheme not in ("http", "https"):
            continue
        if parsed.netloc.lower() != host:
            continue
        if resolved.rstrip("/") == base.rstrip("/"):
            continue
        return resolved

    return ""


def extract(html: str, url: str) -> list[Notice]:
    """Notices on this page, in their own words.

    Pure, so the judgement about what counts as a notice can be tested
    against real markup without going near a network.
    """
    if not html:
        return []

    body = _strip_noise(html)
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
    """One pass over one company's public pages.

    `limitation` is empty on a clean read and a sentence otherwise. Four
    outcomes look identical from an empty list, and they are not the same
    thing at all:

      no website on file    a gap in what we hold, fixable by typing a URL
      we were refused       their robots.txt, or the site was down
      almost no text        fetched fine, and there is nothing in it to
                            read -- drawn by script after load, or an
                            address that is a splash page not a site
      nothing posted        read properly, and they are saying nothing

    The third is the one that would otherwise be mistaken for the fourth,
    and they call for opposite responses: one is a product that cannot see,
    the other is a competitor having a quiet week.

    `alerts_page_read` names the second page this pass read, when the
    homepage linked to one. Worth surfacing rather than keeping internal: a
    company whose alerts page we found is one we will keep up with, and a
    company whose homepage we read alone may simply be posting elsewhere.
    """

    notices: list[Notice]
    limitation: str = ""
    alerts_page_read: str = ""


#: Below this much visible text, we did not really see a page.
#:
#: Two different things land here. A client-rendered site answers 200 with a
#: few hundred bytes of script tags and an empty <div id="root">: everything
#: a reader sees arrives afterwards, from JavaScript we do not run. And a
#: splash page -- a country picker, an age gate -- answers 200 with a
#: handful of links and none of the site behind it. One national courier is
#: built the first way and another greets us the second way.
#:
#: Either way "no notice found" would mean "we did not see the page", and
#: saying the first would be a lie by omission. Consulted only after
#: extraction has come back empty: a site in the middle of a disruption can
#: be mostly banner and little else, and that is a page we read correctly.
MIN_VISIBLE_TEXT = 500


def collect(company: TrackedCompany, client: PoliteClient | None = None) -> Reading:
    """Read what one company is announcing. Never raises.

    Two pages at most -- their homepage, and the page it links to if that
    page is where they keep their alerts. Two rather than one because the
    homepage banner and the dedicated alerts page are both common and a
    company uses one or the other, not both; two rather than a crawl
    because every extra page is a request to somebody else's server for
    something a reader did not ask for.
    """
    if not company.website:
        return Reading(
            [], limitation="No website on file for them, so there is nothing to read."
        )

    if client is None:
        # A client we built is ours to close; one the caller lent us is
        # theirs. Built here and never closed, each reading leaked a
        # connection pool for the life of the process.
        with PoliteClient() as owned:
            return collect(company, owned)

    result = client.get(company.website)

    if not getattr(result, "ok", False) or not getattr(result, "text", ""):
        why = str(getattr(result, "error", "")) or "the site did not answer"
        log.info("notice page unavailable", extra={"company": company.name, "why": why})
        return Reading([], limitation=f"Their site could not be read: {why}.")

    html = result.text
    notices = extract(html, company.website)

    # Their alerts page, if the homepage points at one. Appended rather than
    # replacing: a site can run a banner and keep an archive, and the banner
    # is the more urgent of the two.
    read_too = ""
    target = alerts_page(html, company.website)
    if target:
        page = client.get(target)
        if getattr(page, "ok", False) and getattr(page, "text", ""):
            read_too = target
            seen = {notice.fingerprint for notice in notices}
            for notice in extract(page.text, target):
                if notice.fingerprint not in seen:
                    seen.add(notice.fingerprint)
                    notices.append(notice)

    # Only now is "we could not see the page" worth saying. Asking it first
    # would throw away a lean page that carries a real banner and nothing
    # else -- which is exactly what a site looks like during a disruption.
    if not notices and len(visible_text(html)) < MIN_VISIBLE_TEXT:
        return Reading(
            [],
            limitation=(
                "We fetched their site and there is almost nothing in it to read. "
                "Either the page is drawn by JavaScript after it loads, which we "
                "do not run, or the address we hold is a splash page rather than "
                "their site. Either way, anything they post there is invisible "
                "to us."
            ),
            alerts_page_read=read_too,
        )

    return Reading(notices, alerts_page_read=read_too)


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

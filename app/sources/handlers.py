"""The three ways MarketGrind collects: RSS, HTML and PDF.

Each implements SourceType.fetch() and returns RawItems. None of them knows
about the database, de-duplication or the language model -- which is what makes
adding a fourth kind of source later a self-contained job.

None of them raises. A source being broken is an ordinary event in a run of a
hundred sources, and the collector records it and moves on.
"""

from __future__ import annotations

import datetime as dt
import io
import re
import time
from urllib.parse import urljoin, urlparse

import feedparser

from app.logging import get_logger
from app.models.enums import SourceMethod
from app.sources.http import PoliteClient
from app.sources.schema import FetchOutcome, RawItem, SourceDef, SourceType, Validators

log = get_logger("collector")

#: Don't follow a listing page into more than this many articles in one run.
#: A newspaper front page links to hundreds of things; we want today's news,
#: not an archive crawl.
MAX_ARTICLES_PER_HTML_RUN = 25
MAX_PDFS_PER_RUN = 10

#: Paths that are never articles. Saves a fetch and keeps junk out of the feed.
_NON_ARTICLE_PATHS = re.compile(
    r"/(tag|tags|category|categories|author|authors|page|search|login|register|"
    r"subscribe|privacy|terms|contact|about|advertise|rss|feed|sitemap)(/|$)",
    re.IGNORECASE,
)


def _to_datetime(struct_time) -> dt.datetime | None:
    """Turn feedparser's time tuple into an aware UTC datetime."""
    if not struct_time:
        return None
    try:
        return dt.datetime(*struct_time[:6], tzinfo=dt.UTC)
    except (TypeError, ValueError):
        return None


class RssSource(SourceType):
    """The preferred way to collect: the publisher tells us what is new.

    Cheap for them, reliable for us, and explicitly what the brief asks us to
    favour over scraping.
    """

    method = SourceMethod.RSS

    def fetch(
        self, source: SourceDef, client: PoliteClient, validators: Validators | None = None
    ) -> FetchOutcome:
        if not source.feed_url:
            return FetchOutcome(items=[], ok=False, error="no feed_url configured")

        result = client.get(
            source.feed_url,
            timeout=source.timeout_seconds,
            max_retries=source.max_retries,
            delay=source.polite_delay_seconds,
            etag=validators.etag if validators else None,
            last_modified=validators.last_modified if validators else None,
        )
        if result.not_modified:
            # The feed is the one we read last time. Nothing to parse, and
            # nothing wrong: this is the cheapest answer a publisher can
            # give and the one the conditional request was asking for.
            return FetchOutcome(
                items=[], ok=True, status=result.status,
                elapsed_ms=result.elapsed_ms, not_modified=True,
            )
        if not result.ok or not result.content:
            return FetchOutcome(
                items=[],
                ok=False,
                status=result.status,
                elapsed_ms=result.elapsed_ms,
                error=result.error,
            )

        try:
            parsed = feedparser.parse(result.content)
        except Exception as exc:
            return FetchOutcome(
                items=[], ok=False, status=result.status,
                elapsed_ms=result.elapsed_ms,
                error=f"feed did not parse: {type(exc).__name__}",
            )

        items: list[RawItem] = []
        for entry in getattr(parsed, "entries", []):
            title = (getattr(entry, "title", "") or "").strip()
            url = (getattr(entry, "link", "") or "").strip()
            if not title or not url:
                continue
            published = _to_datetime(
                getattr(entry, "published_parsed", None)
                or getattr(entry, "updated_parsed", None)
            )
            items.append(
                RawItem(
                    url=url,
                    title=title,
                    published_at=published,
                    summary_hint=(getattr(entry, "summary", "") or "")[:600] or None,
                )
            )

        return FetchOutcome(
            items=items, ok=True, status=result.status, elapsed_ms=result.elapsed_ms,
            etag=result.etag, last_modified=result.last_modified,
        )


class HtmlSource(SourceType):
    """For sites with no feed: read a listing page, then read what it links to.

    Used only where verification proved there is no feed. It is slower, more
    fragile and heavier on the publisher, which is why it is the fallback.
    """

    method = SourceMethod.HTML

    def fetch(
        self, source: SourceDef, client: PoliteClient, validators: Validators | None = None
    ) -> FetchOutcome:
        if not source.page_url:
            return FetchOutcome(items=[], ok=False, error="no page_url configured")

        started = time.monotonic()
        listing = client.get(
            source.page_url,
            timeout=source.timeout_seconds,
            max_retries=source.max_retries,
            delay=source.polite_delay_seconds,
        )
        if not listing.ok or not listing.content:
            return FetchOutcome(
                items=[], ok=False, status=listing.status,
                elapsed_ms=listing.elapsed_ms, error=listing.error,
            )

        links = self._article_links(listing.text, source.page_url, source.domain)
        items: list[RawItem] = []

        for url in links[:MAX_ARTICLES_PER_HTML_RUN]:
            page = client.get(
                url,
                timeout=source.timeout_seconds,
                max_retries=0,
                delay=source.polite_delay_seconds,
            )
            if not page.ok or not page.content:
                continue
            title, body, published = extract_article(page.text, url)
            if not title:
                continue
            items.append(
                RawItem(url=url, title=title, published_at=published, body=body)
            )

        return FetchOutcome(
            items=items,
            ok=True,
            status=listing.status,
            elapsed_ms=int((time.monotonic() - started) * 1000),
        )

    @staticmethod
    def _article_links(html: str, base_url: str, domain: str) -> list[str]:
        """Pick the links on a listing page that look like articles."""
        from bs4 import BeautifulSoup

        try:
            soup = BeautifulSoup(html, "html.parser")
        except Exception:
            return []

        found: list[str] = []
        seen: set[str] = set()
        for anchor in soup.find_all("a", href=True):
            url = urljoin(base_url, anchor["href"].strip())
            parsed = urlparse(url)
            if parsed.scheme not in ("http", "https"):
                continue
            # Stay on the publisher's own site. The host itself or one of
            # its subdomains; a substring test let "dawn.com.evil.net" through.
            hostname = (parsed.hostname or "").lower()
            if hostname != domain and not hostname.endswith(f".{domain}"):
                continue
            if _NON_ARTICLE_PATHS.search(parsed.path):
                continue
            # An article URL almost always has some depth and a slug; a bare
            # "/" or "/business" is a section, not a story.
            segments = [s for s in parsed.path.split("/") if s]
            if len(segments) < 2 or len(segments[-1]) < 8:
                continue
            if url in seen:
                continue
            seen.add(url)
            found.append(url)
        return found


class PdfSource(SourceType):
    """For sources that publish notices as PDFs -- tenders, OGRA notifications.

    Finds PDF links on a listing page and reads the text out of each one.
    """

    method = SourceMethod.PDF

    def fetch(
        self, source: SourceDef, client: PoliteClient, validators: Validators | None = None
    ) -> FetchOutcome:
        if not source.page_url:
            return FetchOutcome(items=[], ok=False, error="no page_url configured")

        started = time.monotonic()
        listing = client.get(
            source.page_url,
            timeout=source.timeout_seconds,
            max_retries=source.max_retries,
            delay=source.polite_delay_seconds,
        )
        if not listing.ok or not listing.content:
            return FetchOutcome(
                items=[], ok=False, status=listing.status,
                elapsed_ms=listing.elapsed_ms, error=listing.error,
            )

        from bs4 import BeautifulSoup

        try:
            soup = BeautifulSoup(listing.text, "html.parser")
        except Exception:
            soup = None

        pdf_links: list[tuple[str, str]] = []
        if soup:
            for anchor in soup.find_all("a", href=True):
                href = anchor["href"].strip()
                if ".pdf" not in href.lower():
                    continue
                url = urljoin(source.page_url, href)
                label = (anchor.get_text() or "").strip()[:280]
                pdf_links.append((url, label))

        items: list[RawItem] = []
        for url, label in pdf_links[:MAX_PDFS_PER_RUN]:
            document = client.get(
                url, timeout=source.timeout_seconds, max_retries=0,
                delay=source.polite_delay_seconds,
            )
            if not document.ok or not document.content:
                continue
            text = extract_pdf_text(document.content)
            if not text:
                continue
            # A PDF's own first line is usually a better title than the link
            # text, which is often just "Download" or a reference number.
            first_line = next((ln.strip() for ln in text.splitlines() if len(ln.strip()) > 15), "")
            items.append(
                RawItem(
                    url=url,
                    title=(label or first_line or url.rsplit("/", 1)[-1])[:280],
                    body=text,
                    extra={"content_type": "pdf"},
                )
            )

        return FetchOutcome(
            items=items, ok=True, status=listing.status,
            elapsed_ms=int((time.monotonic() - started) * 1000),
        )


# -- extraction helpers -----------------------------------------------------


def extract_article(html: str, url: str) -> tuple[str | None, str | None, dt.datetime | None]:
    """Pull a title, body and date out of an article page.

    trafilatura does the work: it is built for exactly this and is far better
    at ignoring navigation, related-links blocks and cookie banners than
    anything hand-rolled would be.

    The body returned here is internal only. It is used for analysis and
    de-duplication and is never rendered to a user.
    """
    try:
        import trafilatura

        extracted = trafilatura.extract(
            html,
            url=url,
            include_comments=False,
            include_tables=False,
            with_metadata=True,
            output_format="json",
        )
        if not extracted:
            return None, None, None

        import json

        data = json.loads(extracted)
        title = (data.get("title") or "").strip() or None
        body = (data.get("text") or "").strip() or None

        published = None
        raw_date = data.get("date")
        if raw_date:
            try:
                published = dt.datetime.fromisoformat(raw_date).replace(tzinfo=dt.UTC)
            except ValueError:
                published = None
        return title, body, published
    except Exception as exc:
        log.debug("extraction failed", extra={"url": url, "detail": str(exc)[:120]})
        return None, None, None


def extract_pdf_text(content: bytes, max_pages: int = 12) -> str | None:
    """Read the text out of a PDF.

    Capped at a few pages: tender documents can run to hundreds, and the parts
    that matter -- what is being procured, by whom, closing when -- are at the
    front. Reading all of them would be slow and would mostly collect terms and
    conditions.
    """
    try:
        import pdfplumber

        chunks: list[str] = []
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            for page in pdf.pages[:max_pages]:
                text = page.extract_text() or ""
                if text.strip():
                    chunks.append(text)
        joined = "\n".join(chunks).strip()
        return joined or None
    except Exception as exc:
        log.debug("pdf parse failed", extra={"detail": str(exc)[:120]})
        return None


#: method value -> handler. The collector looks a source up here, which is the
#: single place a new source type needs registering.
class PsxSource(SourceType):
    """A listed company's announcements on the PSX data portal.

    `page_url` is the company page (https://dps.psx.com.pk/company/ILP).
    It is server-rendered: three tables under `#announcements` -- financial
    results, board meetings, others -- each row a date, a title and the
    document. That table is the whole of what a listed company is obliged
    to tell the market, and it is dated and first-party, which no newspaper
    paragraph about the company is.

    Each row becomes one item whose URL is the document, so the same
    announcement is never stored twice. The body is the title restated with
    the company's name and symbol in front, because the analyser's company
    extraction reads the body, and "Financial Results for the 1st Quarter"
    on its own names nobody. The document's own text is added when it can
    be read; many PSX filings are scanned letters and yield nothing, and
    the row is still worth having without it.
    """

    method = SourceMethod.PSX

    def fetch(
        self, source: SourceDef, client: PoliteClient, validators: Validators | None = None
    ) -> FetchOutcome:
        if not source.page_url:
            return FetchOutcome(items=[], ok=False, error="no page_url configured")

        started = time.monotonic()
        page = client.get(
            source.page_url,
            timeout=source.timeout_seconds,
            max_retries=source.max_retries,
            delay=source.polite_delay_seconds,
        )
        if not page.ok or not page.content:
            return FetchOutcome(
                items=[], ok=False, status=page.status,
                elapsed_ms=page.elapsed_ms, error=page.error,
            )

        company, symbol, rows = parse_psx_company_page(page.text, source.page_url)
        if not rows:
            # A failure, not an empty success: every listed company has
            # filings, so a page with none is a layout we no longer parse,
            # and reporting it as fine would hide that for ever.
            return FetchOutcome(
                items=[], ok=False, status=page.status,
                elapsed_ms=int((time.monotonic() - started) * 1000),
                error="no announcements table on the page",
            )

        who = f"{company} ({symbol})" if company and symbol else company or symbol or source.name
        items: list[RawItem] = []
        read = 0
        for when, title, url in rows[:MAX_PSX_ANNOUNCEMENTS_PER_RUN]:
            body = f"{who} announced to the Pakistan Stock Exchange: {title}."
            if read < MAX_PDFS_PER_RUN:
                document = client.get(
                    url, timeout=source.timeout_seconds, max_retries=0,
                    delay=source.polite_delay_seconds,
                )
                read += 1
                if document.ok and document.content:
                    text = extract_pdf_text(document.content)
                    if text:
                        body = f"{body}\n\n{text}"
            items.append(
                RawItem(
                    url=url,
                    title=f"{who}: {title}"[:280],
                    published_at=when,
                    body=body,
                    extra={"content_type": "pdf", "psx_symbol": symbol or ""},
                )
            )

        return FetchOutcome(
            items=items, ok=True, status=page.status,
            elapsed_ms=int((time.monotonic() - started) * 1000),
        )


#: Announcements per pass. A company page lists its last few of each kind;
#: more than this on one visit means the source is new, and the rest arrive
#: on the next pass.
MAX_PSX_ANNOUNCEMENTS_PER_RUN = 12

#: The portal's title reads "ILP - Stock quote for Interloop Limited -
#: Pakistan Stock Exchange (PSX)". The second shape, "Name (SYM)", is the
#: one its meta description uses and is kept as a fallback.
_PSX_TITLE = re.compile(
    r"^\s*(?P<symbol>[A-Z0-9]{2,8})\s+-\s+Stock quote for\s+(?P<name>.+?)\s+-\s+Pakistan Stock Exchange"
)
_PSX_TITLE_ALT = re.compile(r"^\s*(?P<name>.+?)\s*\((?P<symbol>[A-Z0-9]{2,8})\)(?!\s*$)")
_PSX_DATE = re.compile(r"[A-Z][a-z]{2} \d{1,2}, \d{4}")


def parse_psx_company_page(
    html: str, base_url: str
) -> tuple[str | None, str | None, list[tuple[dt.datetime | None, str, str]]]:
    """(company name, symbol, [(date, title, document url)]) from a company page.

    Reads the `<title>` for the name and symbol ("Interloop Limited (ILP) ...")
    and every row under `#announcements` that has a date, a title and a
    document link. Rows without a document are skipped: the URL is the
    identity of the item, and a row without one cannot be told apart from
    the same title posted again next quarter.
    """
    from bs4 import BeautifulSoup

    try:
        soup = BeautifulSoup(html, "html.parser")
    except Exception:
        return None, None, []

    company = symbol = None
    title_tag = soup.find("title")
    if title_tag and title_tag.get_text():
        heading = title_tag.get_text()
        found = _PSX_TITLE.match(heading) or _PSX_TITLE_ALT.match(heading)
        if found:
            company, symbol = found.group("name").strip(), found.group("symbol")

    block = soup.find(id="announcements") or soup
    rows: list[tuple[dt.datetime | None, str, str]] = []
    seen: set[str] = set()
    for tr in block.find_all("tr"):
        cells = tr.find_all("td")
        if len(cells) < 2:
            continue
        when_text = cells[0].get_text(" ", strip=True)
        if not _PSX_DATE.search(when_text):
            continue
        title = cells[1].get_text(" ", strip=True)
        if not title:
            continue
        href = None
        for anchor in tr.find_all("a", href=True):
            candidate = anchor["href"].strip()
            if "download/document" in candidate or candidate.lower().endswith(".pdf"):
                href = candidate
                break
        if not href:
            continue
        url = urljoin(base_url, href)
        if url in seen:
            continue
        seen.add(url)
        try:
            when = dt.datetime.strptime(_PSX_DATE.search(when_text).group(0), "%b %d, %Y")
            when = when.replace(tzinfo=dt.UTC)
        except ValueError:
            when = None
        rows.append((when, title, url))
    return company, symbol, rows


from app.sources.gdelt import GdeltSource  # noqa: E402 -- registered below, after the classes it sits beside

HANDLERS: dict[SourceMethod, SourceType] = {
    SourceMethod.RSS: RssSource(),
    SourceMethod.HTML: HtmlSource(),
    SourceMethod.PDF: PdfSource(),
    SourceMethod.PSX: PsxSource(),
    SourceMethod.GDELT: GdeltSource(),
}

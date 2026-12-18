"""Faster competitor setup: paste a website, or import a CSV.

**From a website.** The page is fetched through `PoliteClient`, which obeys
robots.txt and refuses private and internal addresses on every hop. The
name is the one the site gives itself -- its `og:site_name`, its
`application-name`, or the first part of its `<title>` -- never one we
make up. A page that names nothing is refused with a request to add the
company by name instead.

**From a CSV.** One company a row: `name`, and optionally `website` and
`relationship` (competitor, customer, supplier or other). A header row is
recognised by its `name` column; without one the columns are read in that
order. Each row is added through the same `watch` as a company named on
the Companies page, so a name already watched is updated, not duplicated.
A row that cannot be used is skipped and the reason given.
"""

from __future__ import annotations

import csv
import html
import io
import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import CompanyRelationship
from app.sources.http import literal_host_problem

MAX_ROWS = 200
_SPLIT = re.compile(r"\s+[|–—:-]\s+|\s+[|–—]\s*")
_META = r'<meta[^>]+(?:property|name)=["\']{key}["\'][^>]*content=["\']([^"\']+)["\']'
_META_REVERSED = r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*(?:property|name)=["\']{key}["\']'
_GENERIC = {"home", "homepage", "welcome", "official website", "index"}


def origin(url: str) -> str:
    parsed = urlparse(url.strip())
    return f"{parsed.scheme}://{parsed.hostname}"


def _meta(page: str, key: str) -> str | None:
    for pattern in (_META, _META_REVERSED):
        found = re.search(pattern.format(key=re.escape(key)), page, flags=re.I)
        if found:
            return html.unescape(found.group(1)).strip()
    return None


def name_from_page(page: str) -> str | None:
    """The name a site gives itself, or None."""
    for key in ("og:site_name", "application-name"):
        value = _meta(page, key)
        if value and value.lower() not in _GENERIC:
            return value[:200]
    title = re.search(r"<title[^>]*>(.*?)</title>", page, flags=re.I | re.S)
    if title:
        text = " ".join(html.unescape(title.group(1)).split())
        parts = [part.strip() for part in _SPLIT.split(text) if part.strip()]
        for part in parts:
            if part.lower() not in _GENERIC:
                return part[:200]
    return None


def from_url(db: Session, user, url: str, relationship: CompanyRelationship, client=None):
    """Watch the company a website belongs to. Raises ValueError with a reason."""
    from app.sources.http import PoliteClient
    from app.users.companies import watch

    url = url.strip()
    if url and "://" not in url:
        url = "https://" + url
    if literal_host_problem(url):
        raise ValueError("That is not a website address we can read.")
    own = client is None
    client = client or PoliteClient()
    try:
        page = client.get(url)
    finally:
        if own:
            client.close()
    if page.disallowed:
        raise ValueError("That site asks not to be read by tools like ours. Add the company by name instead.")
    if not page.ok or not page.content:
        raise ValueError("That page could not be read. Add the company by name instead.")
    name = name_from_page(page.content.decode("utf-8", "replace"))
    if not name:
        raise ValueError("That page does not say its company's name. Add it by name instead.")
    company = watch(db, user, name, relationship)
    if not company.website:
        company.website = origin(url)[:300]
        db.commit()
    return company


@dataclass
class ImportResult:
    added: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    skipped: list[tuple[int, str]] = field(default_factory=list)


def import_csv(db: Session, user, text: str) -> ImportResult:
    from app.models.user import TrackedCompany
    from app.sources.normalize import normalize_company
    from app.users.companies import watch

    result = ImportResult()
    rows = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
    if not rows:
        return result
    header = [cell.strip().lower() for cell in rows[0]]
    if "name" in header:
        columns = {key: header.index(key) for key in ("name", "website", "relationship") if key in header}
        body, first_line = rows[1:], 2
    else:
        columns = {"name": 0, "website": 1, "relationship": 2}
        body, first_line = rows, 1
    held = set(db.scalars(select(TrackedCompany.normalized_name).where(TrackedCompany.user_id == user.id)))

    def cell(row: list[str], key: str) -> str:
        index = columns.get(key)
        return row[index].strip() if index is not None and index < len(row) else ""

    for offset, row in enumerate(body[:MAX_ROWS]):
        line = first_line + offset
        name = cell(row, "name")
        if not name:
            if any(part.strip() for part in row):
                result.skipped.append((line, "no name"))
            continue
        kind = (cell(row, "relationship") or "competitor").lower()
        try:
            relationship = CompanyRelationship(kind)
        except ValueError:
            result.skipped.append((line, f"unknown relationship “{kind}”"))
            continue
        key = normalize_company(name)
        if not key:
            result.skipped.append((line, "not a company name"))
            continue
        existed = key in held
        if existed and not cell(row, "relationship"):
            company = db.scalar(
                select(TrackedCompany).where(TrackedCompany.user_id == user.id, TrackedCompany.normalized_name == key)
            )
        else:
            company = watch(db, user, name, relationship)
        website = cell(row, "website")
        if website:
            if "://" not in website:
                website = "https://" + website
            if literal_host_problem(website) is None and not company.website:
                company.website = origin(website)[:300]
                db.commit()
        held.add(key)
        (result.updated if existed else result.added).append(company.name)
    if len(body) > MAX_ROWS:
        result.skipped.append((first_line + MAX_ROWS, f"only the first {MAX_ROWS} rows are read"))
    return result

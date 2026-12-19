"""The same price in several cities, as one official source publishes it.

Source: the Pakistan Bureau of Statistics' weekly Sensitive Price Indicator.
Each week's release page links an "Annex" spreadsheet with the minimum,
average and maximum price of each essential item in each of seventeen
cities, collected by PBS on one day. Those are the only figures shown here:
nothing is averaged, converted or filled in by us. A city PBS reports as 0
for an item (not collected there that week) is left out, not shown as free.

Verified 19 December 2026: robots.txt allows all paths; pbs.gov.pk
publishes no terms-of-use page (the usual addresses return 404). Official
statistics, shown with the release they came from and a link to it;
flagged for a legal check in MORNING_REPORT.md.

The spreadsheet is read with the standard library (an .xlsx is zipped XML),
so no new dependency; a file larger than MAX_BYTES is refused unread.
"""

from __future__ import annotations

import datetime as dt
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.logging import get_logger

log = get_logger("city_prices")

SOURCE_NAME = "Pakistan Bureau of Statistics, Sensitive Price Indicator"
SOURCE_SLUG = "pbs-gov-pk"
MAX_BYTES = 5_000_000
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_ANNEX = re.compile(r'href="(https://www\.pbs\.gov\.pk/[^"]*Annex_[0-9.]+\.xlsx)"', re.I)
_DATE = re.compile(r"PRICES ON (\d{2})-(\d{2})-(\d{4})", re.I)
_CITY = re.compile(r"^(.*?)\s*\(\d+\)\s*$")


@dataclass
class Row:
    item: str
    unit: str
    city: str
    low: float
    average: float
    high: float


def _column(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref).group(0)
    number = 0
    for letter in letters:
        number = number * 26 + (ord(letter) - 64)
    return number


def _sheets(content: bytes) -> list[list[dict[int, str]]]:
    """Every sheet as rows of {column number: text}."""
    if len(content) > MAX_BYTES:
        raise ValueError("spreadsheet too large")
    with zipfile.ZipFile(io.BytesIO(content)) as book:
        if sum(info.file_size for info in book.infolist()) > MAX_BYTES * 10:
            raise ValueError("spreadsheet expands too far")
        shared: list[str] = []
        if "xl/sharedStrings.xml" in book.namelist():
            for item in ET.fromstring(book.read("xl/sharedStrings.xml")).iter(f"{NS}si"):
                shared.append("".join(text.text or "" for text in item.iter(f"{NS}t")))
        names = sorted(
            (name for name in book.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", name)),
            key=lambda name: int(re.search(r"(\d+)\.xml$", name).group(1)),
        )
        out = []
        for name in names:
            rows = []
            for row in ET.fromstring(book.read(name)).iter(f"{NS}row"):
                cells: dict[int, str] = {}
                for cell in row.iter(f"{NS}c"):
                    value = cell.find(f"{NS}v")
                    text = value.text if value is not None and value.text is not None else ""
                    if cell.get("t") == "s" and text:
                        text = shared[int(text)]
                    elif cell.get("t") == "inlineStr":
                        text = "".join(t.text or "" for t in cell.iter(f"{NS}t"))
                    cells[_column(cell.get("r", "A1"))] = text.strip()
                rows.append(cells)
            out.append(rows)
        return out


def _number(text: str) -> float | None:
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def parse_annex(content: bytes) -> tuple[dt.date | None, list[Row]]:
    """The collection date and every reported (item, city) price."""
    found_date: dt.date | None = None
    rows: list[Row] = []
    for sheet in _sheets(content):
        cities: dict[int, str] = {}
        for cells in sheet:
            for text in cells.values():
                match = _DATE.search(text)
                if match and found_date is None:
                    day, month, year = (int(part) for part in match.groups())
                    found_date = dt.date(year, month, day)
            # The header row names a city above each MIN/AVG/MAX triple.
            named = {col: _CITY.match(text).group(1).strip() for col, text in cells.items() if _CITY.match(text)}
            if named and not cells.get(1, "").isdigit():
                cities = named
                continue
            item, unit = cells.get(2, ""), cells.get(3, "")
            # A data row starts with its serial number and names an item; the
            # row under the header that numbers the columns (1, 2, 3 ...) does not.
            if not cities or not item or item.isdigit() or not cells.get(1, "").isdigit():
                continue
            for col, city in cities.items():
                low, average, high = (_number(cells.get(col + offset, "")) for offset in (0, 1, 2))
                if average is None:
                    continue
                rows.append(Row(item=item[:200], unit=unit[:40], city=city[:80], low=low or average,
                                average=average, high=high or average))
    return found_date, rows


def latest_release(db: Session):
    """The newest SPI release page the product has collected from PBS."""
    from app.models.content import Article
    from app.models.source import Source

    return db.scalar(
        select(Article)
        .join(Source, Source.id == Article.source_id)
        .where(Source.slug == SOURCE_SLUG, Article.title.ilike("%Sensitive Price Indicator%"))
        .order_by(Article.published_at.desc().nullslast())
        .limit(1)
    )


def collect(db: Session, client=None) -> int:
    """Read the newest release's annex, once. Returns rows stored."""
    from app.models.workspace import CityPrice
    from app.sources.http import PoliteClient

    release = latest_release(db)
    if release is None:
        return 0
    own = client is None
    client = client or PoliteClient()
    try:
        page = client.get(release.url)
        if not page.ok or not page.content:
            return 0
        link = _ANNEX.search(page.content.decode("utf-8", "replace"))
        if not link:
            log.info("no annex on the release page", extra={"url": release.url})
            return 0
        sheet = client.get(link.group(1))
        if not sheet.ok or not sheet.content:
            return 0
        when, rows = parse_annex(sheet.content)
    finally:
        if own:
            client.close()
    if when is None or not rows:
        return 0
    if db.scalar(select(func.count(CityPrice.id)).where(CityPrice.collected_on == when)):
        return 0
    for row in rows:
        db.add(CityPrice(collected_on=when, item=row.item, unit=row.unit, city=row.city, low=row.low,
                         average=row.average, high=row.high, release_url=release.url, file_url=link.group(1)))
    db.commit()
    return len(rows)


def items(db: Session) -> tuple[dt.date | None, list[str]]:
    from app.models.workspace import CityPrice

    when = db.scalar(select(func.max(CityPrice.collected_on)))
    if when is None:
        return None, []
    names = db.scalars(select(CityPrice.item).where(CityPrice.collected_on == when).distinct().order_by(CityPrice.item))
    return when, list(names)


def compare(db: Session, item: str) -> list:
    """One item across cities on the newest collection day, cheapest first."""
    from app.models.workspace import CityPrice

    when, _ = items(db)
    if when is None:
        return []
    return list(
        db.scalars(
            select(CityPrice)
            .where(CityPrice.collected_on == when, CityPrice.item == item)
            .order_by(CityPrice.average, CityPrice.city)
        )
    )

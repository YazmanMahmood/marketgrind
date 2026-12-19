"""City prices from the SPI annex (app/city_prices.py).

The spreadsheet is built here in the layout PBS used on 17 December 2026:
a header row naming each city above a MIN/AVG/MAX triple, a row numbering
the columns, the collection date, then one row per item.
"""

from __future__ import annotations

import datetime as dt
import io
import zipfile

import pytest

from app import city_prices

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def _cell(ref: str, value) -> str:
    if isinstance(value, (int, float)):
        return f'<c r="{ref}"><v>{value}</v></c>'
    return f'<c r="{ref}" t="inlineStr"><is><t>{value}</t></is></c>'


def _sheet(rows: list[list]) -> str:
    letters = "ABCDEFGHIJ"
    body = "".join(
        f'<row r="{r + 1}">' + "".join(_cell(f"{letters[c]}{r + 1}", v) for c, v in enumerate(row) if v != "") + "</row>"
        for r, row in enumerate(rows)
    )
    return f'<worksheet xmlns="{NS}"><sheetData>{body}</sheetData></worksheet>'


def _book(*sheets: list[list]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as book:
        book.writestr("xl/workbook.xml", f'<workbook xmlns="{NS}"/>')
        for index, rows in enumerate(sheets, start=1):
            book.writestr(f"xl/worksheets/sheet{index}.xml", _sheet(rows))
    return buffer.getvalue()


SHEET = [
    ["", "", "", "APPENDIX-A"],
    ["SL.", "", "", "Islamabad (01)", "", "", "Lahore (05)"],
    ["NO.", "DESCRIPTION", "UNIT", "MIN", "AVG", "MAX", "MIN", "AVG", "MAX"],
    [1, 2, 3, 4, 5, 6, 7, 8, 9],
    ["", "", "", "PRICES ON 17-12-2026"],
    [1, "Wheat Flour Bag", "20 Kg", 3800, 3809.97, 3840, 2550, 2830.03, 3533],
    [2, "Rice IRRI-6/9", "1 Kg", 160, 178.64, 200, 0, 0, 0],
]


def test_every_reported_city_price_is_read_as_published() -> None:
    when, rows = city_prices.parse_annex(_book(SHEET))
    assert when == dt.date(2026, 12, 17)
    flour = [(r.city, r.low, r.average, r.high) for r in rows if r.item == "Wheat Flour Bag"]
    assert flour == [("Islamabad", 3800, 3809.97, 3840), ("Lahore", 2550, 2830.03, 3533)]


def test_a_city_reported_as_zero_is_left_out_not_shown_as_free() -> None:
    _, rows = city_prices.parse_annex(_book(SHEET))
    assert [r.city for r in rows if r.item.startswith("Rice")] == ["Islamabad"]


def test_the_column_numbering_row_is_not_an_item() -> None:
    _, rows = city_prices.parse_annex(_book(SHEET))
    assert {r.item for r in rows} == {"Wheat Flour Bag", "Rice IRRI-6/9"}


def test_a_second_sheet_of_cities_is_read_too() -> None:
    second = [
        ["SL.", "", "", "Karachi (10)"],
        [1, "Wheat Flour Bag", "20 Kg", 3300, 3422.18, 3600],
    ]
    _, rows = city_prices.parse_annex(_book(SHEET, second))
    assert ("Karachi", 3422.18) in {(r.city, r.average) for r in rows}


def test_an_oversized_file_is_refused_unread() -> None:
    with pytest.raises(ValueError):
        city_prices.parse_annex(b"0" * (city_prices.MAX_BYTES + 1))

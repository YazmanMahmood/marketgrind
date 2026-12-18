"""CSV exports (app/users/export.py and GET /api/v1/export/{kind}.csv)."""

from __future__ import annotations

import csv
import datetime as dt
import io

from app.users import export


def test_a_cell_that_looks_like_a_formula_is_defused() -> None:
    for risky in ("=HYPERLINK(\"x\")", "+1", "-2+3", "@SUM(A1)"):
        assert export.safe(risky).startswith("'")
    assert export.safe("Diesel up Rs5") == "Diesel up Rs5"
    assert export.safe(None) == ""
    assert export.safe(dt.date(2026, 12, 19)) == "2026-12-19"


def test_the_csv_quotes_commas_and_keeps_both_ends_of_a_range() -> None:
    text = export.to_csv(["headline", "monthly_low", "monthly_high"], [["Fuel, again", 1200.0, 3400.5]])
    rows = list(csv.reader(io.StringIO(text)))
    assert rows == [["headline", "monthly_low", "monthly_high"], ["Fuel, again", "1200", "3400.5"]]

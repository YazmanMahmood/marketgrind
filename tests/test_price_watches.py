"""Price watch (app/users/price_watches.py).

A watch fires on a verified figure, in the reader's unit, printed after it
was set, and only once until re-armed. The alert quotes the figure and the
sentence it was read from -- nothing computed.
"""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

import pytest

from app.models.workspace import PriceWatch
from app.users import price_watches


def test_above_and_below_are_strict() -> None:
    assert price_watches.crosses("above", 300, 300.5)
    assert not price_watches.crosses("above", 300, 300)
    assert price_watches.crosses("below", 300, 299)
    assert not price_watches.crosses("below", 300, 301)


def test_an_unknown_direction_is_refused() -> None:
    with pytest.raises(ValueError):
        price_watches.create(None, SimpleNamespace(id=1), "diesel", "sideways", 300, None)


def test_the_alert_quotes_the_figure_and_its_sentence() -> None:
    watch = PriceWatch(commodity="diesel", direction="above", threshold=300, unit="PKR_per_litre")
    fact = SimpleNamespace(new_value=305.5, unit="PKR_per_litre", evidence="Diesel now costs Rs305.50 a litre.")
    article = SimpleNamespace(source=SimpleNamespace(name="Dawn"), display_title="Diesel up")
    subject, lines = price_watches.alert_text(watch, fact, article)
    assert subject == "Diesel is above your 300"
    assert lines[0] == "Dawn printed diesel at 305.5 PKR per litre, above the 300 you set."
    assert "Rs305.50 a litre" in lines[1]


def test_check_all_fires_once_and_disarms(monkeypatch) -> None:
    watch = PriceWatch(id=3, user_id=7, commodity="diesel", direction="above", threshold=300,
                       unit=None, active=True, created_at=dt.datetime.now(dt.UTC))
    user = SimpleNamespace(id=7, profile=None)
    fact = SimpleNamespace(id=11, new_value=310, unit="PKR_per_litre", evidence="Rs310")
    article = SimpleNamespace(id=21, source=None, display_title="Diesel up")

    class Db:
        def scalars(self, _query):
            return SimpleNamespace(all=lambda: [watch])

        def get(self, _model, _id):
            return user

        def commit(self):
            pass

    monkeypatch.setattr(price_watches, "first_crossing", lambda db, w, markets: (fact, article))
    sent = []
    fired = price_watches.check_all(Db(), send=lambda db, u, subject, lines, link: sent.append((subject, link)))
    assert len(fired) == 1 and len(sent) == 1
    assert watch.active is False and watch.triggered_value == 310 and watch.triggered_fact_id == 11
    assert sent[0][1].endswith("/feed/21")

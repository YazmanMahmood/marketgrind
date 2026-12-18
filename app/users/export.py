"""CSV exports: the feed, the prices, the estimates. The reader's own rows.

Each export is the same rows the page shows, as plain columns a spreadsheet
opens: dates as ISO strings, numbers unformatted, every estimate as both
ends of its range, never a midpoint. A link column points back at the
source so a figure in a spreadsheet can still be checked.

Cells are protected against spreadsheet formula injection: a value that
starts with =, +, - or @ is written with a leading apostrophe, because the
headlines and quotes in these files were written by other people.
"""

from __future__ import annotations

import csv
import datetime as dt
import io

from sqlalchemy.orm import Session

from app.models.user import User

_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def safe(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.6g}"
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()
    text = str(value)
    return "'" + text if text.startswith(_FORMULA_START) else text


def to_csv(header: list[str], rows: list[list]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(header)
    for row in rows:
        writer.writerow([safe(value) for value in row])
    return buffer.getvalue()


def feed_csv(db: Session, user: User, base: str, limit: int = 1000) -> str:
    from app.users import feed as feed_module
    from app.users.feed import explain_match

    items, _total = feed_module.browse(db, user, limit=limit)
    rows = []
    for item in items:
        article = item.article
        rows.append([
            article.published_at or article.fetched_at,
            article.display_title,
            article.effective_topic.value if article.effective_topic else "",
            article.effective_urgency.value if article.effective_urgency else "",
            article.source.name if article.source else "",
            explain_match(item.match),
            article.url,
            f"{base}/feed/{article.id}",
        ])
    return to_csv(["published", "headline", "topic", "urgency", "source", "why_it_reached_you",
                   "source_link", "marketgrind_link"], rows)


def prices_csv(db: Session, user: User, days: int = 365) -> str:
    from app.business.dependencies import markets_of
    from app.users import facts as facts_module

    rows_out = []
    rows, _total = facts_module.browse(db, days=days, limit=5000, markets=markets_of(user))
    for fact, article in rows:
        rows_out.append([
            fact.effective_date or (article.published_at.date() if article.published_at else None),
            fact.commodity or "",
            float(fact.new_value) if fact.new_value is not None else None,
            float(fact.previous_value) if fact.previous_value is not None else None,
            fact.unit or "",
            getattr(fact, "currency", None) or "",
            article.source.name if article.source else "",
            fact.evidence or "",
            article.url,
        ])
    return to_csv(["date", "commodity", "value", "previous_value", "unit", "currency", "source",
                   "quoted_sentence", "source_link"], rows_out)


def estimates_csv(db: Session, user: User, days: int = 90) -> str:
    from app.impact import ledger as impact_ledger

    data = impact_ledger.build(db, user, window=dt.timedelta(days=days))
    rows = []
    for change in [*data.costs, *data.savings]:
        estimate, article = change.estimate, change.article
        rows.append([
            article.published_at,
            article.display_title,
            estimate.topic.value if getattr(estimate, "topic", None) else "",
            "saving" if change.is_saving else "cost",
            change.smaller,
            change.larger,
            estimate.currency or data.currency,
            estimate.confidence.value if estimate.confidence else "",
            estimate.explanation or "",
            article.url,
        ])
    return to_csv(["published", "headline", "topic", "kind", "monthly_low", "monthly_high", "currency",
                   "confidence", "how_it_was_worked_out", "source_link"], rows)

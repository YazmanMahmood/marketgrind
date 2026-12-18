"""Figures read by rule, for the reports that print them the same way every day.

The model reads most articles, and it should: a tariff ruling or a
shipping notice is written differently every time. But a handful of
reports are formulaic -- the Karachi Cotton Association's spot rate is
printed by the trade press every working day in the same sentence with
the same unit -- and a formulaic report does not need a language model
to find its number. It needs a regular expression and the sentence it
came from.

Two reasons this exists beside the model rather than inside it. First, it
is free: on the day it was written both model providers were out of quota
by early afternoon and every cotton report of the day sat unread, which
for a textile mill is the one price that matters. Second, it is exact: the
figure is the one printed, with the sentence beside it, and nothing was
asked to interpret anything.

A rule writes facts only for an article the model has not yet read, so the
model's fuller reading replaces the rule's when it arrives (the analyser
clears an article's facts before writing its own). Until then the price is
on the page.
"""

from __future__ import annotations

import datetime as dt
import re

from app import countries
from dataclasses import dataclass

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.logging import get_logger
from app.models.content import Article, ArticleContent, ExtractedFact
from app.models.enums import AnalysisStatus, Direction

log = get_logger("rules")

_NUMBER = r"(?P<value>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d{2,6}(?:\.\d+)?)"
_RS = r"(?:Rs|PKR)\.?\s?"

_UP = re.compile(r"\b(increas|rais|up by|rose|higher|gain|climb|jump)", re.IGNORECASE)
_DOWN = re.compile(r"\b(decreas|reduc|down by|fell|lower|cut|declin|slip|drop)", re.IGNORECASE)
_FLAT = re.compile(r"\b(unchanged|steady|stable|maintain|same level|kept|flat)", re.IGNORECASE)

_SENTENCE_END = re.compile(r"(?:(?<=[.!?])|(?<=[.!?][)\"”]))\s+(?=[A-Z\"“(])")

#: Units are spelt the way the model spells them in `extracted_facts`
#: ("PKR_per_litre"), because the facts page keeps one unit per commodity
#: and a rule's reading must sit on the same axis as the model's.


@dataclass(frozen=True)
class RuleFact:
    commodity: str
    unit: str
    new_value: float
    direction: Direction | None
    evidence: str


def sentences(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCE_END.split(text or "") if part.strip()]


def _direction(text: str) -> Direction | None:
    if _FLAT.search(text):
        return Direction.UNCHANGED
    if _UP.search(text):
        return Direction.UP
    if _DOWN.search(text):
        return Direction.DOWN
    return None


def _first_in_band(sentence: str, pattern: re.Pattern[str], low: float, high: float) -> float | None:
    """The first amount the pattern finds that a thing could plausibly cost.

    Outside the band it is the day's change ("by Rs 200 per maund"), a
    per-bale figure or a misprint, and a rule cannot tell which, so it is
    not the price.
    """
    for match in pattern.finditer(sentence):
        amount = float(match.group("value").replace(",", ""))
        if low <= amount <= high:
            return amount
    return None


def _priced(
    text: str,
    *,
    commodity: str,
    unit: str,
    subject: re.Pattern[str],
    price: re.Pattern[str],
    band: tuple[float, float],
    exclude: re.Pattern[str] | None = None,
) -> RuleFact | None:
    """The first sentence about `subject` that prints a plausible `price`.

    The first wins: a daily report states the day's figure once, near the
    top, and quotes last week's lower down.
    """
    for sentence in sentences(text):
        if not subject.search(sentence) or (exclude and exclude.search(sentence)):
            continue
        value = _first_in_band(sentence, price, *band)
        if value is None:
            continue
        return RuleFact(
            commodity=commodity, unit=unit, new_value=value,
            direction=_direction(sentence), evidence=sentence[:500],
        )
    return None


#: The KCA spot rate, as Business Recorder and Dawn print it: "...closed it
#: at Rs 15,200 per maund", "the spot rate ... at Rs 16,000 per maund",
#: "Spot rate of new season 2026-2027 fixed at Rs21,500 per maund".
SPOT_RATE = re.compile(r"spot rate", re.IGNORECASE)
PER_MAUND = re.compile(rf"{_RS}{_NUMBER}\s*per\s+maund", re.IGNORECASE)


#: The KCA's own table, as Business Recorder reprints it every day under
#: the headline "Cotton spot rates": a row for 37.324 kg (one maund) with
#: the ex-gin rate first, then up-country expenses and the ex-Karachi
#: figure. The ex-gin rate is the committee's spot rate -- the number the
#: narrative reports quote "per maund" -- and the model, reading the same
#: table, filed the ex-Karachi figure as rupees per kilogram.
SPOT_TABLE = re.compile(
    r"37\.324\s*KGS?\s+(?P<value>\d{1,3}(?:,\d{3})+|\d{4,6})(?P<rest>[^\n]*)", re.IGNORECASE
)


def cotton_spot_rate(text: str) -> RuleFact | None:
    found = _priced(
        text, commodity="cotton", unit="PKR_per_maund",
        subject=SPOT_RATE, price=PER_MAUND, band=(5_000, 60_000),
    )
    if found is not None:
        return found
    table = SPOT_TABLE.search(text or "")
    if not table:
        return None
    value = float(table.group("value").replace(",", ""))
    if not 5_000 <= value <= 60_000:
        return None
    rest = table.group("rest")
    direction = Direction.UNCHANGED if re.search(r"\bNIL\b", rest, re.IGNORECASE) else None
    line = f"37.324 KG {table.group('value')}{rest}".strip()
    return RuleFact(
        commodity="cotton", unit="PKR_per_maund", new_value=value,
        direction=direction, evidence=f"KCA spot rate table: {line}"[:500],
    )


#: "...while polyester fibre was priced at Rs440 per kilogram." Every daily
#: cotton report ends on it.
POLYESTER = re.compile(r"polyester", re.IGNORECASE)
PER_KG = re.compile(rf"{_RS}{_NUMBER}\s*per\s+(?:kg|kilogram|kilo)\b", re.IGNORECASE)


def polyester_price(text: str) -> RuleFact | None:
    return _priced(
        text, commodity="polyester", unit="PKR_per_kg",
        subject=POLYESTER, price=PER_KG, band=(100, 2_000),
    )


#: OGRA's fortnightly notification, as every paper prints it: "kept the
#: price of petrol unchanged at Rs315 per litre and cut diesel rate by Rs4
#: to Rs337 per litre". Both fuels sit in one sentence, so the figure is
#: taken from the stretch between the fuel's name and the next "per litre",
#: and the last amount in that stretch is the price -- "by Rs4 to Rs337"
#: reads as 337, not 4. The band keeps a daily change out regardless.
PER_LITRE = re.compile(rf"{_RS}{_NUMBER}\s*per\s+litre", re.IGNORECASE)
PETROL = re.compile(r"\bpetrol\b", re.IGNORECASE)
DIESEL = re.compile(r"\b(?:high[- ]speed diesel|diesel|HSD)\b", re.IGNORECASE)


def _fuel(text: str, commodity: str, subject: re.Pattern[str]) -> RuleFact | None:
    for sentence in sentences(text):
        for found in subject.finditer(sentence):
            stretch = sentence[found.start():]
            end = PER_LITRE.search(stretch)
            if not end:
                continue
            stretch = stretch[: end.end()]
            # The other fuel's name inside the stretch means the figure
            # belongs to it, not to this one.
            other = DIESEL if subject is PETROL else PETROL
            if other.search(stretch[len(found.group(0)):]):
                continue
            amounts = [
                float(m.group("value").replace(",", ""))
                for m in PER_LITRE.finditer(stretch)
            ] + [
                float(m.group("value").replace(",", ""))
                for m in re.finditer(rf"{_RS}{_NUMBER}", stretch)
            ]
            price = next((a for a in reversed(amounts) if 150 <= a <= 600), None)
            if price is None:
                continue
            # The verb usually sits just before the fuel's name ("cut diesel
            # rate by", "decreased the price of high-speed diesel") or just
            # after it ("petrol unchanged at"); a wider lead would reach
            # back into the other fuel's clause.
            lead = sentence[max(0, found.start() - 30):found.start() + len(stretch)]
            return RuleFact(
                commodity=commodity, unit="PKR_per_litre", new_value=price,
                direction=_direction(lead) or _direction(sentence), evidence=sentence[:500],
            )
    return None


def petrol_price(text: str) -> RuleFact | None:
    return _fuel(text, "petrol", PETROL)


def diesel_price(text: str) -> RuleFact | None:
    return _fuel(text, "diesel", DIESEL)


#: Business Recorder's interbank close: "The local unit closed the day at
#: 276.30, a gain of Re0.01 against the greenback." Other currencies are
#: reported in the same words, so a sentence naming another country's
#: rupee is passed over, and the band is the rupee's own.
RUPEE = re.compile(r"\b(?:local unit|rupee|PKR)\b", re.IGNORECASE)
FOREIGN_RUPEE = re.compile(r"\b(?:Indian|Sri Lankan|Nepal(?:ese|i)?|Mauritian)\b", re.IGNORECASE)
CLOSE = re.compile(
    r"\b(?:closed|settled|ended|finished)\b[^.]{0,60}?\bat\s+(?:Rs\.?\s?)?(?P<value>\d{3}(?:\.\d+)?)",
    re.IGNORECASE,
)
_STRONGER = re.compile(r"\b(gain|stronger|appreciat|improv|recover)", re.IGNORECASE)
_WEAKER = re.compile(r"\b(loss|lost|weaker|depreciat|fell|declin|slip)", re.IGNORECASE)


def rupee_close(text: str) -> RuleFact | None:
    """The interbank close, as rupees per dollar.

    A gain for the rupee is a fall in this figure, which is why the
    direction is read from the rupee's own words rather than the number.
    """
    for sentence in sentences(text):
        if not RUPEE.search(sentence) or FOREIGN_RUPEE.search(sentence):
            continue
        value = _first_in_band(sentence, CLOSE, 150, 450)
        if value is None:
            continue
        direction: Direction | None = None
        if _FLAT.search(sentence):
            direction = Direction.UNCHANGED
        elif _STRONGER.search(sentence):
            direction = Direction.DOWN
        elif _WEAKER.search(sentence):
            direction = Direction.UP
        return RuleFact(
            commodity="usd_pkr", unit="PKR_per_USD", new_value=value,
            direction=direction, evidence=sentence[:500],
        )
    return None


RULES = (cotton_spot_rate, polyester_price, petrol_price, diesel_price, rupee_close)

#: What a figure for these commodities could possibly be, in the unit the
#: facts page keeps them in. A model that reads "the differential rose to
#: Rs55 per litre" files Rs55 as the petrol price, and one such reading
#: drags a sixteen-reading series. Bands are generous by a factor of two
#: either side of anything seen in a decade; they catch misreadings, not
#: markets.
PLAUSIBLE: dict[tuple[str, str], tuple[float, float]] = {
    ("cotton", "PKR_per_maund"): (5_000, 60_000),
    ("polyester", "PKR_per_kg"): (100, 2_000),
    ("petrol", "PKR_per_litre"): (100, 1_000),
    ("diesel", "PKR_per_litre"): (100, 1_000),
    ("usd_pkr", "PKR_per_USD"): (100, 600),
}


#: Words that mean the figure is for phutti -- cotton as it leaves the
#: field, seed and all -- and not for lint, which is what "cotton" means
#: everywhere else in this product and what the KCA spot rate prices.
SEED_COTTON_WORDS = ("phutti", "seed cotton", "raw cotton", "kapas")


def settle_commodity(commodity: str | None, evidence: str | None) -> str | None:
    """The commodity a figure is really about, read from its own sentence.

    The model files "phutti has risen to Rs10,700 per maund" under cotton,
    because the article is about cotton. On the cotton chart that reading
    sits beside the Rs19,000 spot rate as a forty percent crash. Phutti is
    a different thing with a different price, so it is filed as one.
    """
    if (commodity or "").strip().lower() != "cotton":
        return commodity
    text = (evidence or "").lower()
    if "spot rate" in text:
        return commodity
    if any(word in text for word in SEED_COTTON_WORDS):
        return "seed_cotton"
    return commodity


def plausible(commodity: str | None, unit: str | None, value: float | None) -> bool:
    """Whether a reading sits inside the band for its commodity and unit.

    True when there is no band: the rules only speak about what they know.
    """
    if value is None or not commodity or not unit:
        return True
    band = PLAUSIBLE.get((commodity.strip().lower(), unit.strip()))
    if band is None:
        return True
    return band[0] <= float(value) <= band[1]


def facts_for(text: str) -> list[RuleFact]:
    """Every figure the rules can read out of this text."""
    found = []
    for rule in RULES:
        fact = rule(text)
        if fact is not None:
            found.append(fact)
    return found


def apply(db: Session, article: Article, text: str) -> int:
    """Write the rules' readings for one article, replacing the model's
    reading of the same commodity. Returns how many were written.

    The replacement is the point. The model read "spot rate 18,980 per kg
    ex-Karachi" as rupees per kilogram when the exchange quotes per 37.324
    kg, and eleven such readings would have outvoted the correct ones on
    the facts page. Where a rule has the figure, the rule's reading stands
    and the model's for that commodity goes; the model keeps everything
    the rules do not cover.
    """
    from sqlalchemy import delete

    found = facts_for(text)
    if not found:
        return 0
    when: dt.date | None = article.published_at.date() if article.published_at else None
    db.execute(
        delete(ExtractedFact).where(
            ExtractedFact.article_id == article.id,
            ExtractedFact.commodity.in_([fact.commodity for fact in found]),
        )
    )
    source = getattr(article, "source", None)
    for fact in found:
        db.add(
            ExtractedFact(
                article_id=article.id,
                commodity=fact.commodity,
                direction=fact.direction,
                magnitude=None,
                unit=fact.unit,
                previous_value=None,
                new_value=fact.new_value,
                effective_date=when,
                evidence=fact.evidence,
                currency=countries.currency_for(source.country if source else None),
            )
        )
    return len(found)


def run(db: Session, limit: int = 200) -> int:
    """Apply every rule to unread articles that have a body and no facts.

    Returns how many facts were written. Cheap enough to run on every
    analysis pass: a regular expression over a few hundred bodies.
    """
    has_facts = exists().where(ExtractedFact.article_id == Article.id)
    rows = db.execute(
        select(Article, ArticleContent.body)
        .join(ArticleContent, ArticleContent.article_id == Article.id)
        .where(
            Article.analysis_status == AnalysisStatus.PENDING,
            ArticleContent.body.is_not(None),
            ~has_facts,
        )
        .order_by(Article.fetched_at.desc())
        .limit(limit)
    ).all()

    written = 0
    for article, body in rows:
        written += apply(db, article, f"{article.title or ''}. {body or ''}")
    if written:
        db.commit()
    log.info("rule facts written", extra={"count": written, "articles": len(rows)})
    return written

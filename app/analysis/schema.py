"""The shape of what Groq is allowed to return.

Two principles run through this file.

**Tolerant, but never creative.** A model asked for `"topic": "fuel"` will
occasionally answer `"fuel_prices"` or `"Fuel"`. Rejecting the whole analysis
over that wastes a call that was otherwise perfectly good, so unknown values
fall back to OTHER and are counted. What the parser will *not* do is repair a
number: a magnitude that does not parse becomes null, never a guess, because
null means "we cannot estimate this" and the product says so honestly.

**Facts are read, not computed.** FactOut mirrors `extracted_facts` exactly
and carries `evidence`, the sentence the number came from. Phase 8 does the
arithmetic; the model's job stops at reporting what the article said.
"""

from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.models.enums import (
    Category,
    Confidence,
    Direction,
    EventType,
    Sentiment,
    Topic,
    Urgency,
)

#: The longest summary we will store. The model is asked for two or three
#: sentences; this is the backstop if it writes an essay, and it is also a
#: legal boundary -- our summary must not grow into a reproduction of the
#: article.
MAX_SUMMARY_CHARS = 600

#: Caps on list fields. A model that returns forty company names has
#: misunderstood the task, and storing them would pollute every watchlist.
MAX_COMPANIES = 12
MAX_CITIES = 12
MAX_INDUSTRIES = 8
MAX_FACTS = 10

#: Column widths for the free-text fields below. Each has a `mode="before"`
#: validator that cuts to this, because a `max_length` on its own is a
#: *rejection*: a model that wrote "PKR per 50kg bag, ex-factory Karachi" in
#: the unit field, or a two-line explanation of why an article is irrelevant,
#: raised ValidationError, and three such replies in a row left the article
#: FAILED. The text was fine; only its length was not.
MAX_UNIT_CHARS = 40
MAX_CITY_CHARS = 120
MAX_PROVINCE_CHARS = 60
MAX_REASON_CHARS = 200

_NUMBER = re.compile(r"-?\d[\d,]*\.?\d*")


def _clipped(value: Any, limit: int) -> str | None:
    """Free text cut to what its column holds. Anything that is not text
    becomes null rather than an error, in keeping with the rest of the file:
    tolerant about form, and never a reason to throw the analysis away."""
    if not isinstance(value, str):
        return None
    return value.strip()[:limit] or None


def _coerce_enum(value: Any, enum_cls: type, default: Any) -> Any:
    """Map whatever the model said onto our vocabulary, or fall back.

    Tries the exact value, then a normalised form, then gives up. Giving up is
    a legitimate outcome: OTHER is a real category, not an error state.
    """
    if isinstance(value, enum_cls):
        return value
    if not isinstance(value, str):
        return default

    cleaned = value.strip().lower().replace(" ", "_").replace("-", "_")
    try:
        return enum_cls(cleaned)
    except ValueError:
        pass
    # Last try: match on the member name, so "INTEREST_RATE_SBP" works too.
    for member in enum_cls:
        if member.name.lower() == cleaned:
            return member
    return default


def _coerce_number(value: Any) -> Decimal | None:
    """Pull a number out of whatever the model put in a numeric field.

    Accepts 9.5, "9.5", "Rs 9.5", "9.5%", "1,234.50". Returns None for
    anything else -- including "about 10" and "double", which are not numbers
    and must not be treated as if they were.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        try:
            return Decimal(str(value))
        except InvalidOperation:
            return None
    if not isinstance(value, str):
        return None

    match = _NUMBER.search(value.replace(" ", ""))
    if not match:
        return None
    try:
        return Decimal(match.group(0).replace(",", ""))
    except InvalidOperation:
        return None


#: One name per thing, whatever the model called it. The model writes
#: "high-speed diesel" in one article and "diesel" in the next, "PKR/USD"
#: and "US dollar" for the same rate; every page that draws a series keys
#: on the stored string, so each spelling became its own line with one
#: reading on it and the "What moved" view had nothing to compare. The
#: impact formulas had their own alias list for the same reason; this is
#: applied once, at extraction, so nothing downstream needs one.
COMMODITY_ALIASES: dict[str, str] = {
    "high_speed_diesel": "diesel", "high-speed_diesel": "diesel", "hsd": "diesel",
    "diesel_hsd": "diesel", "light_diesel": "diesel", "ldo": "diesel",
    "motor_spirit": "petrol", "ms": "petrol", "premier_motor_gasoline": "petrol",
    "gasoline": "petrol", "petrol_ms": "petrol",
    "pkr/usd": "usd_pkr", "pkr_usd": "usd_pkr", "usd/pkr": "usd_pkr", "usd-pkr": "usd_pkr",
    "pkr-usd": "usd_pkr", "dollar": "usd_pkr", "us_dollar": "usd_pkr", "usd": "usd_pkr",
    "rupee": "usd_pkr", "rupee_dollar": "usd_pkr", "exchange_rate": "usd_pkr",
    "interbank_dollar": "usd_pkr", "interbank_rate": "usd_pkr", "open_market_dollar": "usd_pkr",
    "electricity_tariff": "electricity", "power_tariff": "electricity", "power": "electricity",
    "base_tariff": "electricity", "electricity_price": "electricity",
    "gas_tariff": "gas", "natural_gas": "gas", "sui_gas": "gas", "gas_price": "gas",
    "cement_bag": "cement", "cement_price": "cement",
    "cotton_yarn": "yarn", "lint_cotton": "cotton", "cotton_lint": "cotton", "raw_cotton": "cotton",
    "cotton_price": "cotton", "phutti": "seed_cotton",
    "wheat_flour": "flour", "atta": "flour", "fine_flour": "flour",
    "sugar_price": "sugar", "refined_sugar": "sugar",
    "policy_rate_sbp": "policy_rate", "interest_rate": "policy_rate", "sbp_policy_rate": "policy_rate",
    "gold_per_tola": "gold", "gold_price": "gold",
}


def canonical_commodity(value: Any) -> str | None:
    """The one stored name for a commodity the model named.

    Lower-cased, spaces to underscores, a bracketed qualifier dropped
    ("petrol (motor spirit)" is petrol), then the alias table. Anything
    unknown is kept as written rather than refused: a new thing with a
    price is still a fact, it just has not earned an alias yet.
    """
    if not isinstance(value, str):
        return None
    cleaned = re.sub(r"\s*\([^)]*\)", "", value.strip().lower())
    cleaned = re.sub(r"[\s]+", "_", cleaned).strip("_")
    if not cleaned:
        return None
    return COMMODITY_ALIASES.get(cleaned, cleaned)[:80]


class FactOut(BaseModel):
    """One number the model read out of the article.

    Every field is optional. An article that says "petrol prices rose" without
    saying by how much yields a fact with a direction and no magnitude, and
    that is the correct outcome -- Phase 8 will report that it cannot put a
    figure on it rather than inventing one.
    """

    commodity: str | None = Field(default=None, max_length=80)
    direction: Direction | None = None
    magnitude: Decimal | None = None
    unit: str | None = Field(default=None, max_length=MAX_UNIT_CHARS)
    previous_value: Decimal | None = None
    new_value: Decimal | None = None
    effective_date: dt.date | None = None
    #: The sentence this came from. Without it the number cannot be checked,
    #: so a fact that arrives with no evidence is dropped in verify.py.
    evidence: str | None = None

    @field_validator("direction", mode="before")
    @classmethod
    def _direction(cls, value: Any) -> Any:
        if value in (None, "", "null"):
            return None
        return _coerce_enum(value, Direction, None)

    @field_validator("magnitude", "previous_value", "new_value", mode="before")
    @classmethod
    def _numbers(cls, value: Any) -> Any:
        return _coerce_number(value)

    @field_validator("effective_date", mode="before")
    @classmethod
    def _date(cls, value: Any) -> Any:
        """Accept an ISO date, and discard anything else.

        Models like to answer "immediately" or "from next month" here. Those
        are not dates and the column is a date, so they become null.
        """
        if value in (None, "", "null", "unknown"):
            return None
        if isinstance(value, dt.date):
            return value
        if isinstance(value, str):
            try:
                return dt.date.fromisoformat(value.strip()[:10])
            except ValueError:
                return None
        return None

    @field_validator("commodity", mode="before")
    @classmethod
    def _commodity(cls, value: Any) -> Any:
        return canonical_commodity(value)

    @field_validator("unit", mode="before")
    @classmethod
    def _unit(cls, value: Any) -> Any:
        return _clipped(value, MAX_UNIT_CHARS)

    @field_validator("evidence", mode="before")
    @classmethod
    def _evidence(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return None
        return value.strip()[:1000] or None

    @property
    def is_empty(self) -> bool:
        """A fact with no number and no direction says nothing worth storing."""
        return (
            self.magnitude is None
            and self.new_value is None
            and self.previous_value is None
            and self.direction is None
        )


class CityOut(BaseModel):
    city: str = Field(max_length=MAX_CITY_CHARS)
    province: str | None = Field(default=None, max_length=MAX_PROVINCE_CHARS)

    @field_validator("city", mode="before")
    @classmethod
    def _city(cls, value: Any) -> Any:
        # A city is required, so a non-string is left for pydantic to refuse;
        # `ArticleAnalysis._cities` has already dropped those entries.
        return _clipped(value, MAX_CITY_CHARS) if isinstance(value, str) else value

    @field_validator("province", mode="before")
    @classmethod
    def _province(cls, value: Any) -> Any:
        return _clipped(value, MAX_PROVINCE_CHARS)


class ArticleAnalysis(BaseModel):
    """The complete result of analysing one article."""

    # -- relevance ---------------------------------------------------------
    pakistan_relevant: bool = False
    relevant: bool = False
    irrelevant_reason: str | None = Field(default=None, max_length=MAX_REASON_CHARS)

    # -- classification ----------------------------------------------------
    topic: Topic = Topic.OTHER
    category: Category = Category.OTHER
    event_type: EventType = EventType.OTHER
    urgency: Urgency = Urgency.LOW
    sentiment: Sentiment = Sentiment.NEUTRAL
    confidence: Confidence = Confidence.MEDIUM

    # -- our own words -----------------------------------------------------
    summary: str | None = None

    # -- entities ----------------------------------------------------------
    companies: list[str] = Field(default_factory=list)
    cities: list[CityOut] = Field(default_factory=list)
    industries: list[str] = Field(default_factory=list)

    # -- numbers -----------------------------------------------------------
    facts: list[FactOut] = Field(default_factory=list)

    #: Set by the parser, not the model: which fields had to fall back to a
    #: default because the model returned something unrecognised. A rising
    #: count here means the prompt needs work, and the admin page shows it.
    coerced_fields: list[str] = Field(default_factory=list)

    @field_validator("topic", mode="before")
    @classmethod
    def _topic(cls, value: Any) -> Any:
        return _coerce_enum(value, Topic, Topic.OTHER)

    @field_validator("category", mode="before")
    @classmethod
    def _category(cls, value: Any) -> Any:
        return _coerce_enum(value, Category, Category.OTHER)

    @field_validator("event_type", mode="before")
    @classmethod
    def _event_type(cls, value: Any) -> Any:
        return _coerce_enum(value, EventType, EventType.OTHER)

    @field_validator("urgency", mode="before")
    @classmethod
    def _urgency(cls, value: Any) -> Any:
        return _coerce_enum(value, Urgency, Urgency.LOW)

    @field_validator("sentiment", mode="before")
    @classmethod
    def _sentiment(cls, value: Any) -> Any:
        return _coerce_enum(value, Sentiment, Sentiment.NEUTRAL)

    @field_validator("confidence", mode="before")
    @classmethod
    def _confidence(cls, value: Any) -> Any:
        return _coerce_enum(value, Confidence, Confidence.MEDIUM)

    @field_validator("summary", mode="before")
    @classmethod
    def _summary(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return None
        return value.strip()[:MAX_SUMMARY_CHARS] or None

    @field_validator("irrelevant_reason", mode="before")
    @classmethod
    def _irrelevant_reason(cls, value: Any) -> Any:
        return _clipped(value, MAX_REASON_CHARS)

    @field_validator("companies", "industries", mode="before")
    @classmethod
    def _string_list(cls, value: Any) -> Any:
        """Models sometimes return a comma-separated string where a list was
        asked for. Both are accepted; anything else becomes an empty list."""
        if isinstance(value, str):
            value = [part for part in value.split(",")]
        if not isinstance(value, list):
            return []
        cleaned: list[str] = []
        for item in value:
            if not isinstance(item, str):
                continue
            text = item.strip()
            if text and text.lower() not in {"none", "n/a", "null", "unknown"}:
                cleaned.append(text[:200])
        return cleaned

    @field_validator("cities", mode="before")
    @classmethod
    def _cities(cls, value: Any) -> Any:
        """Accept either ["Lahore"] or [{"city": "Lahore", "province": "Punjab"}]."""
        if isinstance(value, str):
            value = [value]
        if not isinstance(value, list):
            return []
        cleaned: list[Any] = []
        for item in value:
            if isinstance(item, str) and item.strip():
                cleaned.append({"city": item.strip()[:MAX_CITY_CHARS], "province": None})
            elif isinstance(item, dict) and isinstance(item.get("city"), str) and item["city"].strip():
                cleaned.append(item)
        return cleaned

    @field_validator("facts", mode="before")
    @classmethod
    def _facts(cls, value: Any) -> Any:
        if not isinstance(value, list):
            return []
        return [item for item in value if isinstance(item, dict)]

    @field_validator("companies")
    @classmethod
    def _cap_companies(cls, value: list[str]) -> list[str]:
        return value[:MAX_COMPANIES]

    @field_validator("industries")
    @classmethod
    def _cap_industries(cls, value: list[str]) -> list[str]:
        return value[:MAX_INDUSTRIES]

    @field_validator("cities")
    @classmethod
    def _cap_cities(cls, value: list[CityOut]) -> list[CityOut]:
        return value[:MAX_CITIES]

    @field_validator("facts")
    @classmethod
    def _cap_facts(cls, value: list[FactOut]) -> list[FactOut]:
        return [fact for fact in value[:MAX_FACTS] if not fact.is_empty]


def parse_analysis(payload: dict[str, Any]) -> ArticleAnalysis:
    """Build an ArticleAnalysis from the model's JSON, recording coercions.

    The coercion record is the point: the analysis is used either way, but a
    field that had to fall back is evidence about the prompt, and that
    evidence is worth keeping.
    """
    before = {
        "topic": payload.get("topic"),
        "category": payload.get("category"),
        "event_type": payload.get("event_type"),
        "urgency": payload.get("urgency"),
        "sentiment": payload.get("sentiment"),
    }
    analysis = ArticleAnalysis.model_validate(payload)

    coerced: list[str] = []
    for field_name, raw in before.items():
        if raw is None or not isinstance(raw, str):
            continue
        parsed = getattr(analysis, field_name)
        # Normalise the raw value the same way the validator did before
        # comparing. "Exchange Rate" became exchange_rate, which is the value
        # the model meant -- recognising it is not a coercion and recording it
        # as one would bury the cases that matter under noise.
        normalised = raw.strip().lower().replace(" ", "_").replace("-", "_")
        if normalised != parsed.value:
            coerced.append(f"{field_name}={raw}")
    analysis.coerced_fields = coerced
    return analysis

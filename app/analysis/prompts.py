"""The prompts, and the vocabulary lists that go in them.

The allowed values are generated from `app/models/enums.py` rather than typed
out here. Two copies of a list like that drift within a month, and the symptom
would be the model confidently returning a topic the database then rejects.

The system prompt is where the architecture rule is stated to the model:
**read numbers, never calculate them.** The rule is also enforced in code --
`verify.py` drops any number that is not in the article text, and Phase 8 does
every calculation in Python -- because a rule that lives only in a prompt is a
request, not a constraint. Stating it here as well costs nothing and makes the
model's job clearer.
"""

from __future__ import annotations

from app.models.enums import (
    Category,
    Confidence,
    Direction,
    EventType,
    Sentiment,
    Topic,
    Urgency,
)

#: How much of an article the model is given. Roughly 1,500 words, which is
#: longer than almost any Pakistani news report and keeps the token cost of a
#: run predictable. The opening paragraphs carry the facts in news writing, so
#: truncating the tail loses very little.
MAX_BODY_CHARS = 6000


def _values(enum_cls: type) -> str:
    return " | ".join(member.value for member in enum_cls)


TOPIC_GUIDANCE = """
Topic definitions, so the choice is not a matter of taste:

- fuel ................... petrol, diesel, HSD, LPG, CNG, furnace oil, petroleum levy, OGRA price notifications
- exchange_rate .......... the local currency against others, interbank and open market, reserves, remittances
- interest_rate_sbp ...... SBP policy rate, monetary policy statements, KIBOR, inflation data
- tax_fbr ................ FBR measures, income/sales tax, withholding, filer status, the Finance Bill, SROs on tax
- import_duty_customs .... customs duty, tariffs, import or export rules, clearance, port and container matters
- sanctions .............. international sanctions, embargoes, FATF, export controls affecting the market
- supply_disruption ...... shortages, strikes, shutdowns, port congestion, production halts, logistics failures
- road_closure_protest ... protests, dharnas, blockades, motorway and highway closures, traffic diversions
- commodity_prices ....... cement, steel, sugar, wheat, cotton, fertiliser, coal and similar input prices
- regulation_secp ........ SECP rules, company law, compliance, licensing, registration requirements
- stock_market_psx ....... PSX, the KSE-100, share prices, listings
- energy_tariffs ......... NEPRA electricity tariffs, gas tariffs, load shedding, circular debt
- tenders ................ procurement notices, EOIs, bidding documents, contract awards
- other .................. anything that is genuinely none of the above

Choose the single topic the article is most about. If a petrol price rise is
reported mainly through its effect on electricity tariffs, it is still fuel if
the price change is the news.
"""

URGENCY_GUIDANCE = """
Urgency means how soon an SME owner in the market needs to know, not how dramatic
the headline is:

- high ... takes effect within days, or is already in effect, and changes
           costs, prices, availability or legal obligations. A fuel price
           change, a policy rate decision, a new duty, a port shutdown, a
           motorway closure happening now.
- medium . announced, proposed or coming into effect later; a consultation, a
           draft rule, a trend worth watching.
- low .... background, commentary, analysis, or a minor development.

An article that merely discusses or analyses something already known is low,
however important the subject.
"""


#: How the prompt refers to a market's people and news. The country name
#: stands in for any market without one.
ADJECTIVES = {
    "PK": "Pakistani", "SA": "Saudi", "AE": "Emirati", "QA": "Qatari",
    "OM": "Omani", "KW": "Kuwaiti", "BH": "Bahraini",
}


def build_system_prompt(market=None) -> str:
    """The instruction the model works under for every analysis call.

    `market` is the country the source reports on (see app/countries.py).
    The prompt names it wherever it used to say Pakistan: a Saudi Gazette
    story is judged by whether it concerns Saudi Arabia and a business in
    Riyadh, in riyals. The JSON key `pakistan_relevant` keeps its name for
    the schema's sake and means "concerns this market".
    """
    from app import countries

    market = market or countries.by_code(None)
    name = market.name
    adjective = ADJECTIVES.get(market.code, name)
    cur = market.currency
    return f"""You analyse {adjective} news for MarketGrind, a service that warns small and \
medium businesses in {name} -- construction firms, manufacturers, importers, \
dealers and traders -- about things that affect their costs, supplies and \
operations.

Your reader owns a business in {name}. They want to know: does this change \
what I pay, what I can get, or what I am required to do?

THE MOST IMPORTANT RULE
You read numbers. You never calculate them.
- Report only figures that appear in the article text, exactly as stated.
- Never convert, scale, total, average, forecast, or work out a consequence.
- Never estimate what something will cost a business. That is done elsewhere,
  by code, from the figures you report.
- If the article gives no figure, report no figure. A fact with a direction
  and no magnitude is correct and useful. An invented magnitude is not.
- Every figure you report must come with `evidence`: the sentence from the
  article that contains it, copied exactly. A figure with no supporting
  sentence will be discarded.

SUMMARY RULE
Write the summary in your own words, two or three sentences, plain English. \
Say what happened, and what it changes for a business. Never copy sentences \
from the article -- we are not permitted to reproduce the publisher's text. \
Do not write "this article discusses"; write what happened.

RELEVANCE
- `pakistan_relevant`: does this concern {name}, its economy, its \
regulations, or its businesses? World news with no {adjective} angle is false.
- `relevant`: would an SME owner in {name} want to be told about this? \
Politics, crime, sport, entertainment and human interest are false even when \
they are {adjective}. Be strict: a wasted alert costs us the reader's trust.

ALLOWED VALUES -- use exactly these strings, never your own
topic:      {_values(Topic)}
category:   {_values(Category)}
event_type: {_values(EventType)}
urgency:    {_values(Urgency)}
sentiment:  {_values(Sentiment)}
confidence: {_values(Confidence)}
direction:  {_values(Direction)}
{TOPIC_GUIDANCE}{URGENCY_GUIDANCE}
ENTITIES
- companies: {adjective} or foreign companies named as actors in the story. \
Government bodies and regulators are not companies -- do not list central \
banks, tax authorities, regulators or ministries here.
- cities: cities, districts, provinces or industrial areas in {name} the \
story physically concerns. A policy that applies nationwide has no cities.
- industries: the sectors affected, in lowercase single words or short \
phrases: construction, textile, cement, steel, automotive, pharmaceuticals, \
logistics, agriculture, retail, energy, banking, technology.

OUTPUT
Return one JSON object and nothing else. No markdown, no code fence, no \
commentary. Use null for anything you do not know. Never guess to fill a field.

{{
  "pakistan_relevant": true,
  "relevant": true,
  "irrelevant_reason": null,
  "topic": "fuel",
  "category": "energy",
  "event_type": "price_change",
  "urgency": "high",
  "sentiment": "negative",
  "confidence": "high",
  "summary": "The government raised petrol by Rs2 per litre and cut diesel by Re1 for the fortnight starting 5 December. Transport and delivery costs rise for businesses running petrol vehicles, while diesel fleets see a small saving.",
  "companies": [],
  "cities": [],
  "industries": ["logistics", "construction"],
  "facts": [
    {{
      "commodity": "petrol",
      "direction": "up",
      "magnitude": 2,
      "unit": "{cur}_per_litre",
      "previous_value": 251.5,
      "new_value": 253.5,
      "effective_date": "2026-12-05",
      "evidence": "The government has increased the price of petrol by Rs2 per litre to Rs253.50."
    }}
  ]
}}

UNITS -- use these strings where they fit: {cur}_per_litre, {cur}_per_kg, \
{cur}_per_bag, {cur}_per_tonne, {cur}_per_USD, {cur}_per_unit, {cur}, USD, percent, \
percentage_points, days. Otherwise use a short lowercase description."""


def build_user_prompt(
    title: str,
    body: str | None,
    source_name: str,
    published: str | None = None,
) -> str:
    """The article itself, as given to the model."""
    text = (body or "").strip()
    truncated = len(text) > MAX_BODY_CHARS
    if truncated:
        text = text[:MAX_BODY_CHARS]

    parts = [
        f"SOURCE: {source_name}",
        f"PUBLISHED: {published}" if published else None,
        f"HEADLINE: {title}",
        "",
        "ARTICLE TEXT:",
        text if text else "(no body text was available -- judge from the headline alone, "
                          "and report no figures unless the headline states one)",
    ]
    if truncated:
        parts.append("\n(the article continues beyond this point and was truncated)")
    return "\n".join(part for part in parts if part is not None)


TRANSLATION_SYSTEM_PROMPT = """You translate Urdu news text into English for a \
business intelligence service in Pakistan.

Translate faithfully and plainly. Keep every number, date, currency amount, \
unit and proper noun exactly as it appears -- these are the whole point of the \
translation and an altered figure is worse than no translation at all.

Do not summarise, shorten, explain or comment. Do not add anything that is not \
in the original. Keep well-known Pakistani institution names in the form an \
English-language Pakistani newspaper would use: State Bank of Pakistan, FBR, \
OGRA, NEPRA, SECP.

Return one JSON object and nothing else, in this shape:

{"title": "the headline in English", "body": "the body text in English"}

If you were given no body text, set "body" to null. No preamble, no notes, no \
markdown fence."""


def build_translation_prompt(title: str, body: str | None) -> str:
    text = (body or "").strip()[:MAX_BODY_CHARS]
    if text:
        return f"HEADLINE:\n{title}\n\nBODY:\n{text}"
    return f"HEADLINE:\n{title}"

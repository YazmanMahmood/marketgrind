"""The keyword pre-filter: deciding what is worth asking Groq about.

Two reasons this exists, and the second is the important one.

The obvious reason is cost. Several of the feeds that verification found are
site-wide rather than business sections -- The News and Daily Times both lead
with entertainment -- so a run that sent everything to Groq would spend most
of its rate limit on film reviews.

The less obvious reason is that a model asked "is this relevant to a Pakistani
cement importer?" about a celebrity wedding will sometimes say yes. Not often,
but often enough to put nonsense in somebody's inbox. A keyword gate it never
sees costs nothing and cannot be talked round.

The filter is deliberately generous in what it keeps. Dropping a real alert is
far worse than paying for one wasted call, so a single business signal is
enough to pass, and official sources skip the signal test entirely. Every
decision is recorded on the article in `prefilter_reason`, and the admin portal
shows what was dropped -- an over-eager filter must be visible, not silent.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

#: Tiers whose publishers exist to announce things that matter: regulators,
#: ministries, procurement portals. If OGRA posts it, we ask about it, even if
#: the headline is as bare as "Notification No. 4(3)/2026".
OFFICIAL_TIERS = frozenset({"1", "1b"})


@dataclass(frozen=True)
class PrefilterResult:
    """Why an article was kept or dropped. Stored on the article either way."""

    keep: bool
    reason: str
    #: Which signal words were seen, for the admin page and for tuning. Not
    #: passed to the model -- it must read the article, not our hints.
    matched: tuple[str, ...] = ()

    def __bool__(self) -> bool:
        return self.keep


# -- what is never worth a call ---------------------------------------------
#
# Matched against the headline only. Body text wanders: a serious piece about
# textile exports can mention a cricket sponsorship in paragraph nine. A
# headline is what the piece is actually about.
#
# Kept conservative on purpose. A word here silently costs us alerts, so
# nothing ambiguous belongs in it -- "star", "hit", "drama" and "final" all
# appear in ordinary business headlines and are all absent below.

_DROP_WORDS_EN = (
    # sport
    "cricket", "odi", "test match", "t20", "psl", "wicket", "batsman", "batting",
    "bowler", "innings", "footballer", "fifa", "olympic", "hockey team",
    "world cup", "premier league", "tournament", "squad",
    # screen and showbiz
    "showbiz", "bollywood", "hollywood", "lollywood", "actress", "actor",
    "film star", "movie", "box office", "singer", "song", "album", "drama serial",
    "celebrity", "red carpet", "trailer", "episode", "netflix", "oscar",
    # lifestyle filler
    "horoscope", "recipe", "weight loss", "skincare", "zodiac", "viral video",
    "wedding photos", "birthday",
)

#: Urdu equivalents, checked against the Urdu headline directly. The pre-filter
#: runs *before* translation on purpose -- translating a film review into
#: English only to drop it is a call we have already paid for.
_DROP_WORDS_UR = (
    "کرکٹ",      # cricket
    "فٹبال",     # football
    "ہاکی",      # hockey
    "اداکارہ",   # actress
    "اداکار",    # actor
    "شوبز",      # showbiz
    "بالی وڈ",   # Bollywood
    "گلوکار",    # singer
    "فلم",       # film
    "ڈرامہ",     # drama
)


# -- what is worth a call ----------------------------------------------------
#
# Grouped by the topic they point at. The grouping is for us -- the admin page
# shows which signal fired -- and the hint is never shown to the model, which
# has to classify the topic from the article itself.

SIGNALS_EN: dict[str, tuple[str, ...]] = {
    "fuel": (
        "petrol", "diesel", "hsd", "furnace oil", "lpg", "cng", "fuel price",
        "petroleum", "ogra", "crude", "levy",
    ),
    "exchange_rate": (
        "rupee", "dollar", "usd", "exchange rate", "interbank", "forex",
        "remittance", "reserves", "devaluation", "greenback", "open market",
    ),
    "interest_rate_sbp": (
        "state bank", "sbp", "policy rate", "monetary policy", "kibor",
        "interest rate", "discount rate", "inflation", "cpi", "benchmark rate",
    ),
    "tax_fbr": (
        "fbr", "tax", "taxation", "withholding", "sales tax", "income tax",
        "filer", "non-filer", "customs duty", "refund", "revenue board",
        "finance bill", "budget", "levy", "surcharge", "tariff",
    ),
    "import_duty_customs": (
        "import", "export", "customs", "duty", "tariff", "clearance",
        "port", "container", "shipment", "cargo", "consignment", "smuggl*",
        "trade deficit", "lc", "letter of credit", "wto", "free trade",
    ),
    "sanctions": (
        "sanction", "embargo", "blacklist", "ofac", "fatf", "grey list",
        "restriction on trade", "export control",
    ),
    "supply_disruption": (
        "shortage", "supply chain", "disruption", "strike", "shutdown",
        "lockdown", "backlog", "congestion", "stock out", "halt production",
        "suspend operations", "shut down",
    ),
    "road_closure_protest": (
        "protest", "dharna", "road closed", "road closure", "motorway",
        "highway", "blockade", "sit-in", "rally", "traffic diversion",
        "m-1", "m-2", "m-5", "m-9", "n-5", "gt road", "indus highway",
    ),
    # Kept in step with the commodities in app/business/industries.py: a word
    # missing here drops the article before anybody sees it, however central
    # that input is to somebody's trade. Three real Business Recorder stories
    # -- copper, gold, world food prices -- were lost that way before a test
    # tied the two lists together.
    "commodity_prices": (
        "cement", "steel", "rebar", "sugar", "wheat", "flour", "cotton",
        "yarn", "fertiliser", "fertilizer", "urea", "commodity", "price hike",
        "price increase", "price cut", "scrap", "coal", "palm oil",
        # metals
        "copper", "aluminium", "aluminum", "gold", "silver", "zinc",
        # food and agriculture
        "rice", "maize", "food price*", "cooking oil", "ghee", "soyoil",
        "soybean", "milk", "poultry", "pulses", "tea",
        # building and industrial inputs
        "sand", "gravel", "bricks", "concrete", "bitumen", "asphalt", "timber",
        "glass", "paint", "tyre*", "lubricant*",
        # process inputs
        "polymer", "resin", "plastic", "chemical*", "dye*", "paper",
        "packaging", "pharmaceutical*", "polyester", "fabric", "pesticide*",
        "dap", "medicine*", "medical equipment", "oxygen",
        # what retail and technology actually buy
        "electronics", "appliance*", "fmcg", "hardware", "server*",
        "bandwidth", "freight",
        # the vehicle trade. "car" and "vehicle" are broad enough to admit a
        # road-accident story, which the drop words then catch; the
        # alternative is dropping every price story about the thing the
        # trade exists to sell.
        "vehicle*", "car", "cars", "motorcycle*", "motorbike*", "tractor*",
        "spare part*", "auto part*", "batter*",
        # property
        "land", "plot", "tiles", "marla", "kanal",
        # furniture and furnishing
        "wood", "plywood", "mdf", "chipboard", "particle board", "veneer",
        "foam", "leather", "rexine", "upholstery", "polish", "adhesive",
        "furniture",
        # how a price story is usually written
        "per tola", "per bag", "per kg", "per maund", "per litre", "per liter",
        "wholesale price", "retail price", "spot price", "futures",
    ),
    "regulation_secp": (
        "secp", "regulat*", "compliance", "circular", "notification",
        "ordinance", "amendment", "licensing", "registration", "sro",
    ),
    "stock_market_psx": (
        "psx", "stock exchange", "kse-100", "kse 100", "index", "bourse",
        "shares", "equities", "market capitalisation", "market capitalization",
    ),
    "energy_tariffs": (
        "nepra", "electricity", "power tariff", "gas tariff", "ogdcl",
        "gas", "lng", "solar",
        "sui gas", "load shedding", "loadshedding", "grid", "ipps",
        "circular debt", "wapda", "k-electric", "sngpl", "ssgc",
    ),
    "tenders": (
        "tender", "procurement", "eoi", "bidding", "bid document",
        "prequalification", "ppra", "auction", "contract award",
    ),
    "business_general": (
        "economy", "economic", "gdp", "imf", "world bank", "adb",
        "investment", "industry", "manufacturing", "textile", "aptma",
        "exporter", "importer", "chamber of commerce", "fpcci", "sme",
        "business", "trade body", "profit", "revenue", "turnover",
        "factory", "mill", "plant", "construction", "cartel", "ccp",
        "bank", "banking", "loan", "financing", "credit line",
    ),
}

SIGNALS_UR: dict[str, tuple[str, ...]] = {
    "fuel": ("پیٹرول", "ڈیزل", "تیل", "ایل پی جی", "پٹرولیم"),
    "exchange_rate": ("ڈالر", "روپے", "روپیہ", "زرمبادلہ", "ترسیلات"),
    "interest_rate_sbp": ("اسٹیٹ بینک", "سٹیٹ بینک", "شرح سود", "مہنگائی", "زری پالیسی"),
    "tax_fbr": ("ٹیکس", "ایف بی آر", "بجٹ", "محصولات"),
    "import_duty_customs": ("درآمد", "برآمد", "کسٹم", "ڈیوٹی", "بندرگاہ", "اسمگلنگ"),
    "supply_disruption": ("ہڑتال", "قلت", "بندش", "رسد"),
    "road_closure_protest": ("احتجاج", "دھرنا", "موٹروے", "شاہراہ", "ٹریفک"),
    "commodity_prices": ("قیمت", "قیمتوں", "سیمنٹ", "چینی", "گندم", "آٹا", "کپاس", "کھاد"),
    "energy_tariffs": ("بجلی", "گیس", "ٹیرف", "لوڈشیڈنگ", "نیپرا"),
    "stock_market_psx": ("اسٹاک ایکسچینج", "حصص"),
    "business_general": ("معیشت", "کاروبار", "تجارت", "صنعت", "سرمایہ کاری", "برآمدات"),
}


#: How a word is marked as an open-ended stem rather than a whole word.
#: `smuggl*` matches smuggling, smuggled and smugglers; `smuggl` on its own
#: would match none of them.
STEM_MARKER = "*"


def _compile(words: tuple[str, ...]) -> re.Pattern[str]:
    """Match whole words, so `gas` does not fire on `Vegas`.

    Boundaries are applied at both ends. The first version of this applied the
    lookbehind to the alternation without grouping it, which in a regex binds
    to the first alternative only -- so every word after the first matched
    anywhere at all, and `port` fired on "supporting" and "Report". Both ends
    are now inside an explicit group.

    Common inflections are allowed, because `import` has to match `imports`
    and `price hike` has to match `price hikes`. Anything more open-ended is
    marked with a trailing `*`.
    """
    exact = [w.strip() for w in words if not w.endswith(STEM_MARKER)]
    stems = [w.strip().rstrip(STEM_MARKER) for w in words if w.endswith(STEM_MARKER)]

    branches = []
    if exact:
        alternatives = "|".join(re.escape(word) for word in exact)
        branches.append(rf"(?:{alternatives})(?:s|es|ed|ing)?")
    if stems:
        alternatives = "|".join(re.escape(word) for word in stems)
        branches.append(rf"(?:{alternatives})[a-z]*")

    pattern = "|".join(branches)
    return re.compile(rf"(?<![a-z])(?:{pattern})(?![a-z])", re.IGNORECASE)


_DROP_EN = _compile(_DROP_WORDS_EN)
_SIGNAL_EN = {topic: _compile(words) for topic, words in SIGNALS_EN.items()}


def _urdu_hits(text: str, words: tuple[str, ...]) -> list[str]:
    """Plain substring search. Urdu is written without the word boundaries a
    regex `\\b` understands, and its letters join, so `\\b` finds nothing
    useful here."""
    return [word for word in words if word in text]


def prefilter(
    title: str,
    body: str | None = None,
    tier: str | None = None,
    max_signals: int = 6,
) -> PrefilterResult:
    """Decide whether this article is worth a Groq call.

    The headline carries the decision; the first part of the body is used only
    to rescue an article whose headline was uninformative ("SRO 1234(I)/2026
    issued"), which is exactly how official notifications read.
    """
    headline = (title or "").strip()
    if not headline:
        return PrefilterResult(False, "no headline")

    # 1. Things we never ask about, whatever else is in them.
    dropped = _DROP_EN.search(headline)
    if dropped:
        return PrefilterResult(False, f"not business news: {dropped.group(0).strip()}")

    urdu_dropped = _urdu_hits(headline, _DROP_WORDS_UR)
    if urdu_dropped:
        return PrefilterResult(False, f"not business news: {urdu_dropped[0]}")

    # 2. Official sources are asked about everything that survived step 1.
    #    A regulator does not publish for fun, and its headlines are often too
    #    terse to contain a keyword at all.
    if tier in OFFICIAL_TIERS:
        return PrefilterResult(True, "official source", ("tier " + tier,))

    # 3. Everything else needs at least one business signal. The headline is
    #    checked first; the body only if the headline said nothing.
    matched = _signals_in(headline)
    where = "headline"
    if not matched and body:
        matched = _signals_in(body[:1500])
        where = "body"

    if not matched:
        return PrefilterResult(False, "no business keyword in headline or body")

    return PrefilterResult(True, f"matched in {where}", tuple(matched[:max_signals]))


def _signals_in(text: str) -> list[str]:
    """Every distinct signal word found, labelled with the topic it hints at."""
    found: list[str] = []
    for topic, pattern in _SIGNAL_EN.items():
        for hit in pattern.findall(text):
            label = f"{topic}:{hit.lower().strip()}"
            if label not in found:
                found.append(label)
    for topic, words in SIGNALS_UR.items():
        for hit in _urdu_hits(text, words):
            label = f"{topic}:{hit}"
            if label not in found:
                found.append(label)
    return found


def topic_hints(result: PrefilterResult) -> list[str]:
    """The topics the matched keywords point at, most-matched first.

    Used on the admin page to show why an article was kept, and in Phase 4 to
    compare the filter's guess against what the model decided. It is never
    sent to the model.
    """
    counts: dict[str, int] = {}
    for label in result.matched:
        topic = label.split(":", 1)[0]
        counts[topic] = counts.get(topic, 0) + 1
    return [topic for topic, _ in sorted(counts.items(), key=lambda kv: -kv[1])]

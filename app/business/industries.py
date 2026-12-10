"""The industry taxonomy, and what each industry depends on.

Three things hang off this table, and the third is the one that matters.

**The list offered at registration.** Twelve industries plus "other", which
takes free text -- a tile-maker in Hub should not have to call themselves
"manufacturing" if they would rather not.

**The operations questions asked next.** A haulier is asked about fleet size
and routes; a retailer is asked about categories and sales channels. Asking a
retailer about cement is how a form teaches somebody that the product does not
understand them.

**Which news is theirs.** This is the point. The model already labels every
article with the industries it affects, and the pipeline already pulls out the
commodities named in it. Neither was ever compared against the reader's own
industry, so a cement price rise reached a logistics company with the same
prominence as a diesel revision. `dependencies_for` is that comparison: the
commodities an industry actually buys, the topics that move its costs, and the
model's labels that count as its own sector.

Everything here is a plain table rather than a model call. An industry's
dependencies do not change between requests, a rupee figure resting on them
has to be auditable, and a business owner who disagrees with our reading should
be able to correct it in their profile rather than argue with a language model.
The defaults are a starting point, not a verdict: `BusinessProfile` carries the
user's own materials and commodities, and those win.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.models.enums import Topic


@dataclass(frozen=True)
class Industry:
    """One industry, and what a business in it is exposed to."""

    slug: str
    label: str
    #: What businesses here buy. Matched against the commodity on an extracted
    #: fact, and against the materials a user lists in their own profile.
    commodities: tuple[str, ...] = ()
    #: The topics that move this industry's costs, most important first. Used
    #: to pre-tick the monitoring choices at sign-up and to rank the feed.
    topics: tuple[Topic, ...] = ()
    #: The labels the model uses for this sector on an article. Several, because
    #: "logistics" and "transport" are the same industry to a reader.
    article_labels: tuple[str, ...] = ()
    #: The operations questions worth asking somebody in this industry. Shown
    #: at onboarding; every one of them is optional.
    questions: tuple[tuple[str, str, str], ...] = ()  # (field, label, hint)

    @property
    def all_labels(self) -> frozenset[str]:
        return frozenset({self.slug, *self.article_labels})


#: Asked of everyone, whatever they do. Kept out of the per-industry lists so
#: that the questions below are only ever the ones that would sound odd to
#: somebody in a different trade.
COMMON_QUESTIONS: tuple[tuple[str, str, str], ...] = (
    (
        "main_products",
        "What you sell",
        "A line is plenty. It helps us judge which price moves reach you.",
    ),
    (
        "main_materials",
        "What you buy",
        "The inputs you spend most on. We only price a commodity move when the "
        "commodity is one you listed.",
    ),
)


INDUSTRIES: tuple[Industry, ...] = (
    Industry(
        slug="construction",
        label="Construction and building materials",
        commodities=(
            "cement", "steel", "rebar", "sand", "gravel", "bricks", "concrete",
            "bitumen", "asphalt", "paint", "timber", "glass", "copper", "aluminium",
        ),
        topics=(
            Topic.COMMODITY_PRICES, Topic.FUEL, Topic.IMPORT_DUTY_CUSTOMS,
            Topic.INTEREST_RATE_SBP, Topic.TENDERS, Topic.ENERGY_TARIFFS,
        ),
        article_labels=("construction", "real estate", "cement", "property", "housing"),
        questions=(
            ("ops_materials", "Main materials",
             "Cement, steel, sand — whatever you buy most of."),
            ("ops_cities", "Cities you build in",
             "Separate with commas. Road closures and local disruption follow these."),
            ("ops_suppliers", "Main suppliers", "Optional. We watch for news about them."),
            ("ops_procurement", "How often you buy",
             "Weekly, monthly, per project — a price rise hurts more the sooner you buy."),
        ),
    ),
    Industry(
        slug="real_estate",
        label="Property and real estate",
        # An agency buys almost nothing physical, and a developer buys what a
        # builder buys. The short list is the developer's; an agency's real
        # exposure is in the topics below, not in a commodity.
        commodities=("land", "cement", "steel", "bricks", "tiles", "paint"),
        topics=(
            # The policy rate first, deliberately. In a market where a plot is
            # bought on financing or held as a store of value, a rate decision
            # moves demand faster than any input price -- which is the reverse
            # of the construction business this was folded into until now.
            Topic.INTEREST_RATE_SBP, Topic.TAX_FBR, Topic.REGULATION_SECP,
            Topic.COMMODITY_PRICES, Topic.TENDERS, Topic.ENERGY_TARIFFS,
        ),
        article_labels=(
            "real estate", "property", "housing", "construction",
            "development authority", "land",
        ),
        questions=(
            ("ops_property_types", "What you deal in",
             "Plots, apartments, houses, commercial, farmhouses."),
            ("ops_role", "Your side of it",
             "Agency, developer, builder, investor — or several."),
            ("ops_cities", "Cities and societies you work in",
             "Separate with commas. Approvals and development news follow these."),
            ("ops_listings", "Roughly how many active listings",
             "Optional. Helps us judge how much a demand shift is worth to you."),
        ),
    ),
    Industry(
        slug="automotive",
        label="Vehicle buying and selling",
        commodities=(
            "vehicles", "cars", "motorcycles", "spare parts", "tyres",
            "batteries", "lubricants", "petrol", "diesel",
        ),
        topics=(
            # Duty and the rupee lead because most of what this trade sells is
            # imported outright or assembled from imported kits, so a duty
            # revision or a rupee slide reaches the forecourt before it
            # reaches anybody's cost sheet.
            Topic.IMPORT_DUTY_CUSTOMS, Topic.EXCHANGE_RATE,
            Topic.INTEREST_RATE_SBP, Topic.TAX_FBR, Topic.FUEL,
            Topic.COMMODITY_PRICES,
        ),
        article_labels=(
            "auto", "automotive", "automobile", "vehicles", "cars",
            "motorcycles", "auto parts",
        ),
        questions=(
            ("ops_vehicle_segments", "What you trade in",
             "New cars, used cars, motorcycles, commercial vehicles, parts."),
            ("ops_sales_channel", "How you sell",
             "Showroom, online marketplace, auction, export."),
            ("ops_cities", "Cities you operate in", "Separate with commas."),
            ("ops_financing", "Do you sell on financing",
             "Optional. If you do, a policy-rate decision reaches your sales "
             "volume and not just your borrowing."),
        ),
    ),
    Industry(
        slug="furniture",
        label="Furniture and home furnishing",
        commodities=(
            "timber", "wood", "plywood", "mdf", "chipboard", "veneer", "foam",
            "fabric", "leather", "steel", "hardware", "paint", "polish",
            "adhesive", "glass", "upholstery",
        ),
        topics=(
            Topic.COMMODITY_PRICES, Topic.IMPORT_DUTY_CUSTOMS,
            Topic.EXCHANGE_RATE, Topic.ENERGY_TARIFFS, Topic.FUEL,
            Topic.TAX_FBR,
        ),
        article_labels=(
            "furniture", "furnishing", "wood", "timber", "home decor",
            "interiors", "woodwork",
        ),
        questions=(
            ("ops_products", "What you make or sell",
             "Beds, sofas, office furniture, kitchens, fittings."),
            ("ops_materials", "Main materials",
             "Timber, board, foam, fabric — whatever you buy most of."),
            ("ops_channel", "How you sell",
             "Showroom, to order, wholesale, export, online."),
            ("ops_cities", "Cities you sell in", "Separate with commas."),
        ),
    ),
    Industry(
        slug="logistics",
        label="Logistics and transportation",
        commodities=("diesel", "petrol", "hsd", "lubricants", "tyres", "cng", "lng"),
        topics=(
            Topic.FUEL, Topic.ROAD_CLOSURE_PROTEST, Topic.SUPPLY_DISRUPTION,
            Topic.IMPORT_DUTY_CUSTOMS, Topic.TAX_FBR, Topic.ENERGY_TARIFFS,
        ),
        article_labels=("logistics", "transport", "transportation", "shipping", "freight", "ports"),
        questions=(
            ("ops_fleet_size", "Fleet size", "How many vehicles you run."),
            ("ops_vehicle_types", "Vehicle types", "Prime movers, flatbeds, vans."),
            ("ops_routes", "Main routes",
             "Karachi–Lahore, M-2, the port road. Closures on these reach you first."),
            ("ops_fuel_spend", "Monthly fuel spend (Rs)",
             "Optional, and the single most useful number for pricing a fuel revision."),
        ),
    ),
    Industry(
        slug="manufacturing",
        label="Manufacturing",
        commodities=(
            "steel", "aluminium", "copper", "plastic", "resin", "polymer", "chemicals",
            "paper", "packaging", "electricity", "gas", "coal", "furnace oil",
        ),
        topics=(
            Topic.ENERGY_TARIFFS, Topic.COMMODITY_PRICES, Topic.IMPORT_DUTY_CUSTOMS,
            Topic.EXCHANGE_RATE, Topic.FUEL, Topic.TAX_FBR,
        ),
        article_labels=("manufacturing", "industry", "industrial", "engineering", "chemicals"),
        questions=(
            ("ops_products", "What you manufacture", ""),
            ("ops_raw_materials", "Raw materials", "The inputs you buy in volume."),
            ("ops_energy", "Energy you run on",
             "Grid electricity, gas, furnace oil, captive power."),
            ("ops_supplier_locations", "Where your suppliers are",
             "Local, imported, or both — this decides how a rupee move reaches you."),
        ),
    ),
    Industry(
        slug="food_agriculture",
        label="Food and agriculture",
        commodities=(
            "wheat", "flour", "sugar", "rice", "palm oil", "cooking oil", "ghee",
            "maize", "fertiliser", "urea", "dap", "pesticide", "milk", "poultry",
        ),
        topics=(
            Topic.COMMODITY_PRICES, Topic.FUEL, Topic.ENERGY_TARIFFS,
            Topic.IMPORT_DUTY_CUSTOMS, Topic.SUPPLY_DISRUPTION, Topic.TAX_FBR,
        ),
        article_labels=("food", "agriculture", "fmcg", "farming", "dairy", "poultry"),
        questions=(
            ("ops_products", "What you produce or sell", ""),
            ("ops_raw_materials", "Main inputs", "Wheat, sugar, oil, fertiliser."),
            ("ops_cities", "Where you operate", "Separate with commas."),
            ("ops_cold_chain", "Cold chain or storage",
             "Optional. Power tariffs and load shedding hit storage hardest."),
        ),
    ),
    Industry(
        slug="retail",
        label="Retail and e-commerce",
        commodities=("packaging", "electronics", "appliances", "textiles", "fmcg"),
        topics=(
            Topic.TAX_FBR, Topic.EXCHANGE_RATE, Topic.IMPORT_DUTY_CUSTOMS,
            Topic.COMMODITY_PRICES, Topic.FUEL, Topic.REGULATION_SECP,
        ),
        article_labels=("retail", "e-commerce", "ecommerce", "fmcg", "consumer"),
        questions=(
            ("ops_categories", "Product categories", "What you sell, broadly."),
            ("ops_suppliers", "Main suppliers", "Optional."),
            ("ops_channels", "Sales channels", "Shops, online, wholesale, marketplaces."),
            ("ops_cities", "Where you sell", "Separate with commas."),
        ),
    ),
    Industry(
        slug="textile",
        label="Textile and garments",
        commodities=("cotton", "yarn", "fabric", "polyester", "dyes", "electricity", "gas"),
        topics=(
            Topic.COMMODITY_PRICES, Topic.EXCHANGE_RATE, Topic.ENERGY_TARIFFS,
            Topic.IMPORT_DUTY_CUSTOMS, Topic.TAX_FBR, Topic.SUPPLY_DISRUPTION,
        ),
        article_labels=(
            "textile", "textiles", "garments", "apparel", "cotton", "hosiery",
            "knitwear", "spinning", "weaving", "yarn", "denim", "home textiles",
        ),
        questions=(
            ("ops_products", "What you make", "Yarn, fabric, garments, home textiles."),
            ("ops_raw_materials", "Main inputs", "Cotton, yarn, dyes."),
            ("ops_export_share", "Share of sales exported",
             "Optional. Exporters feel a rupee move the opposite way to importers."),
            ("ops_energy", "Energy you run on", "Grid, gas, captive power."),
        ),
    ),
    Industry(
        slug="energy",
        label="Energy",
        commodities=("furnace oil", "lng", "gas", "coal", "electricity", "diesel", "solar"),
        topics=(
            Topic.ENERGY_TARIFFS, Topic.FUEL, Topic.REGULATION_SECP,
            Topic.COMMODITY_PRICES, Topic.EXCHANGE_RATE, Topic.TENDERS,
        ),
        article_labels=("energy", "power", "oil", "gas", "petroleum", "electricity"),
        questions=(
            ("ops_products", "What you supply", ""),
            ("ops_cities", "Where you operate", "Separate with commas."),
            ("ops_regulator", "Who regulates you", "NEPRA, OGRA, both, neither."),
        ),
    ),
    Industry(
        slug="technology",
        label="Technology and software",
        commodities=("electronics", "hardware", "servers", "bandwidth"),
        topics=(
            Topic.EXCHANGE_RATE, Topic.TAX_FBR, Topic.REGULATION_SECP,
            Topic.IMPORT_DUTY_CUSTOMS, Topic.ENERGY_TARIFFS,
        ),
        article_labels=("tech", "technology", "software", "it", "telecom", "startups"),
        questions=(
            ("ops_products", "What you build or sell", ""),
            ("ops_billing_currency", "Do you bill in dollars?",
             "Optional. It decides which way a rupee move goes for you."),
            ("ops_cities", "Where your team is", "Separate with commas."),
        ),
    ),
    Industry(
        slug="healthcare",
        label="Healthcare",
        commodities=(
            "pharmaceuticals", "medicines", "active pharmaceutical ingredient",
            "medical equipment", "oxygen",
        ),
        topics=(
            Topic.IMPORT_DUTY_CUSTOMS, Topic.EXCHANGE_RATE, Topic.REGULATION_SECP,
            Topic.COMMODITY_PRICES, Topic.ENERGY_TARIFFS, Topic.TAX_FBR,
        ),
        article_labels=("healthcare", "health", "pharma", "pharmaceuticals", "medical"),
        questions=(
            ("ops_products", "What you provide", "Clinic, hospital, pharmacy, distribution."),
            ("ops_raw_materials", "What you import or buy",
             "Medicines, equipment, active ingredients."),
            ("ops_cities", "Where you operate", "Separate with commas."),
        ),
    ),
    Industry(
        slug="financial_services",
        label="Financial services",
        commodities=(),
        topics=(
            Topic.INTEREST_RATE_SBP, Topic.REGULATION_SECP, Topic.STOCK_MARKET_PSX,
            Topic.EXCHANGE_RATE, Topic.TAX_FBR,
        ),
        article_labels=("banking", "finance", "financial", "insurance", "psx"),
        questions=(
            ("ops_products", "What you offer", "Lending, insurance, advisory, payments."),
            ("ops_regulator", "Who regulates you", "SBP, SECP, both."),
            ("ops_cities", "Where you operate", "Separate with commas."),
        ),
    ),
    Industry(
        slug="import_export",
        label="Import and export",
        commodities=("containers", "freight", "customs duty"),
        topics=(
            Topic.EXCHANGE_RATE, Topic.IMPORT_DUTY_CUSTOMS, Topic.SUPPLY_DISRUPTION,
            Topic.SANCTIONS, Topic.TAX_FBR, Topic.COMMODITY_PRICES,
        ),
        article_labels=("trade", "import", "export", "shipping", "customs", "ports"),
        questions=(
            ("ops_products", "What you trade", ""),
            ("ops_supplier_locations", "Which countries you trade with", ""),
            ("ops_ports", "Which ports you clear through", "Karachi, Port Qasim, Gwadar, dry ports."),
            ("ops_procurement", "How often you ship", ""),
        ),
    ),
    Industry(
        slug="other",
        label="Other",
        commodities=(),
        topics=(Topic.FUEL, Topic.EXCHANGE_RATE, Topic.TAX_FBR, Topic.INTEREST_RATE_SBP),
        article_labels=(),
        questions=(
            ("ops_industry_other", "What would you call your industry?",
             "In your own words. We would rather use yours than force you into ours."),
            ("ops_products", "What you sell", ""),
            ("ops_cities", "Where you operate", "Separate with commas."),
        ),
    ),
)

_BY_SLUG = {industry.slug: industry for industry in INDUSTRIES}

#: The fallback for a profile whose industry we do not recognise -- an older
#: row, or free text somebody typed. It depends on the things every Pakistani
#: business depends on and nothing more, which is honest rather than empty.
FALLBACK = _BY_SLUG["other"]


def industry_by_slug(slug: str | None) -> Industry:
    """The industry record, or the deliberately thin fallback.

    Never raises and never returns None: this is called while rendering a page,
    and a profile naming an industry we have since renamed must not take the
    dashboard down with it.
    """
    if not slug:
        return FALLBACK
    key = slug.strip().lower().replace(" ", "_").replace("-", "_")
    if key in _BY_SLUG:
        return _BY_SLUG[key]
    # Tolerate the labels as well as the slugs, and the handful of names the
    # earlier free-text list used.
    for industry in INDUSTRIES:
        if key == industry.label.lower().replace(" ", "_") or key in industry.all_labels:
            return industry
    return FALLBACK


def label_for(slug: str | None) -> str:
    """The industry's display name, or the user's own words if we have none."""
    industry = industry_by_slug(slug)
    if industry is FALLBACK and slug and slug.strip().lower() != "other":
        return slug.strip()
    return industry.label


@dataclass
class Dependencies:
    """What one business is exposed to: the table, plus what they told us.

    The user's own answers are merged on top of the industry defaults rather
    than replacing them, because somebody who lists "diesel" has told us
    something extra about themselves, not corrected our reading of their trade.
    """

    industry: Industry
    commodities: frozenset[str] = field(default_factory=frozenset)
    topics: tuple[Topic, ...] = ()
    labels: frozenset[str] = field(default_factory=frozenset)
    keywords: frozenset[str] = field(default_factory=frozenset)

    #: Below this length a term is matched on word boundaries rather than as a
    #: bare substring. "api" as a dependency matched a story about *capital*
    #: gains tax, which is the kind of false positive that makes a reader stop
    #: trusting the whole feed. Longer terms keep the loose match, because
    #: that is what lets "diesel" find "high speed diesel".
    SHORT_TERM = 5

    @classmethod
    def names(cls, term: str, text: str, words: set[str] | None = None) -> bool:
        """Whether `text` names `term`, by the rule SHORT_TERM describes.

        The one place the rule is written down. It is also what the keyword
        match in `app/alerts/matching.py` uses, because a reader who asked
        us to watch "tax" was being shown every story about taxis, and "gas"
        found Las Vegas -- the same bug the commodity match had already been
        cured of, by this test.

        `words` is the pre-split word set of `text`, for a caller that checks
        many terms against the same text.
        """
        if len(term) < cls.SHORT_TERM:
            if words is None:
                words = set(re.findall(r"[a-z0-9]+", text))
            return term in words
        return term in text

    def mentions_commodity(self, name: str | None) -> str | None:
        """The dependency this commodity matches, or None.

        Substring either way round for anything long enough to be unambiguous,
        because the model writes "high speed diesel" where a user writes
        "diesel". Short terms are matched as whole words instead, in both
        directions -- see SHORT_TERM. The guard used to cover only the
        dependency side, so a fact the model labelled "tile" reached a
        retailer through "textiles": the needle was short and nobody checked.
        """
        if not name:
            return None
        needle = name.strip().lower().replace("_", " ")
        if not needle:
            return None

        words = set(re.findall(r"[a-z0-9]+", needle))
        for known in self.commodities:
            if self.names(known, needle, words) or self.names(needle, known):
                return known
        return None

    def covers_label(self, label: str | None) -> bool:
        """Whether an industry label the model assigned is this business's own."""
        if not label:
            return False
        return label.strip().lower().replace("_", " ") in self.labels


def _split(text: str | None) -> list[str]:
    """Free text into a clean list of terms.

    The trailing punctuation strip is not cosmetic. These values are shown to
    the reader verbatim -- "it is about diesel., which you buy" is what a user
    saw before it -- because somebody writing "Cement, steel rebar, diesel."
    ends their sentence like a human being rather than like a form.
    """
    if not text:
        return []
    cleaned = text.replace("\n", ",").replace(";", ",").replace("/", ",")
    terms = []
    for part in cleaned.split(","):
        term = part.strip().strip(".!?:'\"()[]").strip().lower()
        if term:
            terms.append(term)
    return terms


def dependencies_for(profile) -> Dependencies:
    """Everything one business is exposed to, from the table and their profile.

    A missing profile gets the fallback rather than an empty set: a reader who
    has not finished onboarding should still see fuel and the rupee, which
    reach every business in the country.
    """
    if profile is None:
        return Dependencies(
            industry=FALLBACK,
            commodities=frozenset(),
            topics=FALLBACK.topics,
            labels=frozenset(),
        )

    industry = industry_by_slug(getattr(profile, "industry", None))

    own = set()
    for attribute in ("main_materials", "main_products"):
        own.update(_split(getattr(profile, attribute, None)))

    keywords = {
        word for word in _split(getattr(profile, "monitoring_keywords", None))
    }

    return Dependencies(
        industry=industry,
        commodities=frozenset({*industry.commodities, *own}),
        topics=industry.topics,
        labels=frozenset({label.replace("_", " ") for label in industry.all_labels}),
        keywords=frozenset(keywords),
    )

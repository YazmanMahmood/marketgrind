"""What businesses in each industry depend on, in detail.

This replaces the flat tuple of commodity words that `industries.py` carried.
That list was adequate for *matching* -- deciding whether a cement story
reaches a builder -- and inadequate for everything else, because it had no
structure a person could read, edit or price.

Three things each entry now carries, and each exists because something in the
product needs it:

``category``   Materials and operational costs are different kinds of thing.
               A builder reasoning about their costs thinks "what I buy" and
               "what it costs me to run", and a single alphabetical list of
               twenty-six words serves neither.
``unit``       What a price in this thing is quoted in: cement by the bag,
               steel by the tonne, diesel by the litre. Stated even when we
               hold no price, so a detail view can say "PKR per bag — no
               observations yet" rather than leaving a reader guessing what
               the number would have meant.
``aliases``    What a Pakistani newspaper calls it. "Crush", "aggregate" and
               "gravel" are one input; "rebar", "reinforcement bar" and "sariya"
               are another. Matching on one spelling drops the rest.

**These are defaults, not findings.** Nothing here asserts that a particular
business uses a particular input. A profile starts from its industry's list
and the owner adds and removes from there -- `app/business/dependencies.py`
holds that, and their answer always wins.
"""

from __future__ import annotations

import functools
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Dependency:
    """One thing a business may depend on."""

    slug: str
    label: str
    category: str              # "material" | "operational"
    unit: str = ""             # how a price in it is quoted
    aliases: tuple[str, ...] = ()
    #: Shown in the detail view when we hold nothing, so an empty chart still
    #: tells the reader what it is waiting for.
    note: str = ""

    @property
    def match_terms(self) -> frozenset[str]:
        """Everything this dependency is called, for matching article facts."""
        return frozenset({self.slug.replace("_", " "), self.label.lower(), *self.aliases})


MATERIAL = "material"
OPERATIONAL = "operational"


def _d(slug, label, category, unit="", aliases=(), note="") -> Dependency:
    return Dependency(slug, label, category, unit, tuple(aliases), note)


#: Costs nearly every business in Pakistan carries, whatever it does. Merged
#: into every industry rather than repeated in each, so adding one reaches
#: everybody at once.
UNIVERSAL: tuple[Dependency, ...] = (
    _d("diesel", "Diesel", OPERATIONAL, "PKR per litre",
       ("hsd", "high speed diesel", "high-speed diesel", "light diesel")),
    _d("petrol", "Petrol", OPERATIONAL, "PKR per litre", ("motor spirit",)),
    _d("electricity", "Electricity", OPERATIONAL, "PKR per unit",
       ("power tariff", "electricity tariff", "per unit")),
    _d("usd_pkr", "US dollar", OPERATIONAL, "PKR per USD",
       ("usd/pkr", "usd pkr", "dollar", "interbank rate", "exchange rate")),
    _d("policy_rate", "Borrowing rate", OPERATIONAL, "percent",
       ("policy rate", "kibor", "discount rate", "interest rate")),
    _d("labour", "Labour", OPERATIONAL, "PKR per day",
       ("wages", "minimum wage", "daily wage", "labor")),
    _d("transport", "Transport and freight", OPERATIONAL, "PKR per trip",
       ("freight", "haulage", "trucking", "logistics cost")),
    _d("taxes", "Taxes and duties", OPERATIONAL, "percent",
       ("sales tax", "withholding", "customs duty", "regulatory duty", "fed")),
)


CONSTRUCTION: tuple[Dependency, ...] = (
    # -- building materials -------------------------------------------------
    _d("cement", "Cement", MATERIAL, "PKR per bag", ("cement bag", "opc", "portland")),
    _d("steel", "Steel and rebar", MATERIAL, "PKR per tonne",
       ("rebar", "reinforcement bar", "sariya", "steel bar", "billet", "scrap")),
    _d("sand", "Sand", MATERIAL, "PKR per cubic foot", ("ravi sand", "chenab sand")),
    _d("aggregate", "Crush and aggregates", MATERIAL, "PKR per cubic foot",
       ("crush", "gravel", "margalla crush", "shingle", "ballast")),
    _d("bricks", "Bricks and blocks", MATERIAL, "PKR per thousand",
       ("brick", "block", "concrete block")),
    _d("ready_mix", "Ready-mix concrete", MATERIAL, "PKR per cubic metre",
       ("ready mix", "readymix", "rmc", "concrete")),
    # The named woods are here rather than in the furniture list because
    # `ALL` keeps the first definition of a slug it sees, so a second
    # `timber` elsewhere would be silently shadowed and its aliases lost. One
    # definition, shared by everyone who buys the thing. A sheesham price is
    # a timber price to a builder too.
    _d("timber", "Timber", MATERIAL, "PKR per cubic foot",
       ("wood", "lumber", "shuttering", "sheesham", "deodar", "kail", "hardwood")),
    _d("glass", "Glass", MATERIAL, "PKR per square foot",
       ("float glass", "glazing", "mirror")),
    _d("aluminium", "Aluminium", MATERIAL, "PKR per kg", ("aluminum", "aluminium section")),
    _d("tiles", "Tiles", MATERIAL, "PKR per square foot", ("tile", "ceramic", "porcelain")),
    _d("paint", "Paints and coatings", MATERIAL, "PKR per litre",
       ("paints", "coating", "emulsion", "enamel")),
    _d("waterproofing", "Waterproofing", MATERIAL, "PKR per square foot",
       ("waterproof", "membrane", "damp proof")),
    _d("roofing", "Roofing", MATERIAL, "PKR per square foot",
       ("roof sheet", "roofing sheet", "corrugated")),
    _d("electrical", "Electrical supplies", MATERIAL, "PKR",
       ("cable", "wiring", "copper wire", "switchgear", "conduit")),
    _d("plumbing", "Plumbing supplies", MATERIAL, "PKR",
       ("pipe", "ppr", "upvc", "fittings")),
    _d("sanitary", "Sanitary fittings", MATERIAL, "PKR", ("sanitary ware", "bathroom fittings")),
    _d("hvac", "HVAC equipment", MATERIAL, "PKR", ("air conditioning", "chiller", "ducting")),
    _d("insulation", "Insulation", MATERIAL, "PKR per square foot",
       ("thermal insulation", "thermopore", "glass wool")),
    _d("copper", "Copper", MATERIAL, "PKR per kg", ("copper wire", "copper rod")),
    _d("bitumen", "Bitumen and asphalt", MATERIAL, "PKR per tonne", ("asphalt", "tar")),
    # -- running the business ----------------------------------------------
    _d("machinery", "Machinery and equipment hire", OPERATIONAL, "PKR per day",
       ("equipment rental", "plant hire", "excavator", "crane", "shuttering hire")),
    _d("water", "Water", OPERATIONAL, "PKR per tanker", ("water tanker", "bowser")),
    _d("imported_materials", "Imported materials", OPERATIONAL, "percent",
       ("import duty", "landed cost", "customs")),
)


LOGISTICS: tuple[Dependency, ...] = (
    _d("tyres", "Tyres", MATERIAL, "PKR each",
       ("tyre", "tire", "tires", "truck tyre")),
    _d("lubricants", "Lubricants", MATERIAL, "PKR per litre",
       ("engine oil", "lube", "lubricant", "motor oil")),
    _d("spare_parts", "Spare parts", MATERIAL, "PKR", ("spares", "parts")),
    _d("cng", "CNG and LNG", OPERATIONAL, "PKR per kg", ("lng", "gas")),
    _d("tolls", "Tolls and road charges", OPERATIONAL, "PKR per trip",
       ("toll", "motorway charges")),
    # Shared with the vehicle trade, which buys the same goods to resell
    # rather than to run. One definition, so a price in either reaches both.
    _d("vehicles", "Vehicles", MATERIAL, "PKR",
       ("truck", "prime mover", "trailer", "car", "cars", "motorcycle",
        "bike", "cbu", "ckd", "used car", "vehicle price", "tractor")),
    _d("insurance", "Insurance", OPERATIONAL, "percent", ("goods in transit",)),
    _d("warehousing", "Warehousing", OPERATIONAL, "PKR per square foot",
       ("warehouse", "storage")),
    _d("permits", "Route permits and fitness", OPERATIONAL, "PKR per vehicle",
       ("route permit", "fitness certificate", "vehicle token")),
    _d("telematics", "Tracking and telematics", OPERATIONAL, "PKR per month",
       ("tracker", "vehicle tracking", "fleet tracking")),
)


MANUFACTURING: tuple[Dependency, ...] = (
    _d("steel", "Steel", MATERIAL, "PKR per tonne", ("billet", "scrap", "hrc", "crc")),
    _d("aluminium", "Aluminium", MATERIAL, "PKR per kg", ("aluminum",)),
    _d("copper", "Copper", MATERIAL, "PKR per kg", ()),
    _d("polymer", "Polymer and resin", MATERIAL, "PKR per kg",
       ("resin", "plastic", "pp", "pe", "pvc granules")),
    _d("chemicals", "Chemicals", MATERIAL, "PKR per kg", ("chemical", "solvent")),
    _d("packaging", "Packaging", MATERIAL, "PKR", ("carton", "corrugated", "film")),
    _d("paper", "Paper", MATERIAL, "PKR per tonne", ("kraft", "board")),
    _d("gas", "Gas", OPERATIONAL, "PKR per mmbtu", ("sui gas", "rlng", "lng")),
    _d("furnace_oil", "Furnace oil", OPERATIONAL, "PKR per tonne", ("fo", "hfo")),
    _d("coal", "Coal", OPERATIONAL, "PKR per tonne", ()),
    _d("machinery", "Machinery and spares", OPERATIONAL, "PKR", ("plant", "spares")),
)


TEXTILE: tuple[Dependency, ...] = (
    # Lint, as the KCA spot rate prices it. Phutti is its own entry below: a
    # phutti figure on the lint chart reads as a forty percent crash.
    _d("cotton", "Cotton", MATERIAL, "PKR per maund", ("lint", "cotton lint", "spot rate")),
    _d("seed_cotton", "Seed cotton (phutti)", MATERIAL, "PKR per 40kg",
       ("phutti", "raw cotton", "kapas")),
    _d("yarn", "Yarn", MATERIAL, "PKR per bag", ("cotton yarn", "spun yarn")),
    _d("fabric", "Fabric", MATERIAL, "PKR per metre", ("greige", "cloth")),
    _d("polyester", "Polyester", MATERIAL, "PKR per kg", ("psf", "pet")),
    _d("dyes", "Dyes and chemicals", MATERIAL, "PKR per kg", ("dye", "dyestuff")),
    _d("accessories", "Trims and accessories", MATERIAL, "PKR",
       ("trims", "buttons", "zippers", "labels")),
    _d("packaging", "Packaging", MATERIAL, "PKR", ("carton", "polybag")),
    _d("gas", "Gas", OPERATIONAL, "PKR per mmbtu", ("sui gas", "rlng")),
    _d("machinery", "Machinery and spares", OPERATIONAL, "PKR", ("loom", "spindle")),
    _d("effluent", "Water and effluent treatment", OPERATIONAL, "PKR per month",
       ("etp", "effluent treatment", "waste water")),
)


RETAIL: tuple[Dependency, ...] = (
    _d("fmcg", "Grocery and FMCG stock", MATERIAL, "PKR",
       ("fmcg", "grocery", "consumer goods", "kiryana")),
    _d("electronics", "Electronics", MATERIAL, "PKR", ("mobile", "laptop", "television")),
    _d("appliances", "Appliances", MATERIAL, "PKR", ("white goods", "home appliance")),
    _d("garments", "Garments and apparel", MATERIAL, "PKR",
       ("apparel", "clothing", "readymade garments")),
    _d("footwear", "Footwear", MATERIAL, "PKR per pair", ("shoes", "chappal")),
    _d("cosmetics", "Cosmetics and personal care", MATERIAL, "PKR",
       ("personal care", "toiletries")),
    _d("stationery", "Stationery", MATERIAL, "PKR", ("paper goods", "school supplies")),
    _d("furniture", "Furniture", MATERIAL, "PKR", ("furnishing",)),
    _d("packaging", "Packaging", MATERIAL, "PKR", ("carton", "shopping bag")),
    _d("rent", "Shop rent", OPERATIONAL, "PKR per month", ("rental", "lease")),
    _d("imported_goods", "Imported stock", OPERATIONAL, "percent",
       ("import duty", "landed cost")),
    _d("payment_fees", "Payment and delivery fees", OPERATIONAL, "percent",
       ("courier", "delivery charges", "card fee")),
    _d("refrigeration", "Refrigeration and display", OPERATIONAL, "PKR per month",
       ("display chiller", "display freezer")),
    _d("marketing", "Advertising and promotion", OPERATIONAL, "PKR per month",
       ("advertising", "promotion")),
)


FOOD_AGRICULTURE: tuple[Dependency, ...] = (
    _d("wheat", "Wheat and flour", MATERIAL, "PKR per maund", ("flour", "atta", "wheat")),
    _d("sugar", "Sugar", MATERIAL, "PKR per kg", ()),
    _d("rice", "Rice", MATERIAL, "PKR per maund", ("paddy", "basmati")),
    _d("cooking_oil", "Cooking oil and ghee", MATERIAL, "PKR per litre",
       ("palm oil", "ghee", "soyoil", "edible oil")),
    _d("maize", "Maize", MATERIAL, "PKR per maund", ("corn",)),
    _d("fertiliser", "Fertiliser", MATERIAL, "PKR per bag", ("urea", "dap", "fertilizer")),
    _d("pesticide", "Pesticides", MATERIAL, "PKR per litre", ("pesticides", "crop protection")),
    _d("milk", "Milk and dairy", MATERIAL, "PKR per litre", ("dairy",)),
    _d("poultry", "Poultry and feed", MATERIAL, "PKR per kg", ("chicken", "feed")),
    _d("seeds", "Seeds", MATERIAL, "PKR per bag", ("seed", "certified seed")),
    _d("pulses", "Pulses", MATERIAL, "PKR per kg", ("daal", "lentils", "gram")),
    _d("tea", "Tea", MATERIAL, "PKR per kg", ("black tea",)),
    _d("cold_storage", "Cold storage", OPERATIONAL, "PKR per tonne", ("cold chain",)),
    _d("farm_machinery", "Tractors and farm machinery", OPERATIONAL, "PKR",
       ("tractor", "harvester", "thresher")),
    _d("irrigation", "Irrigation and tubewell", OPERATIONAL, "PKR per acre",
       ("tubewell", "canal water", "irrigation")),
)


ENERGY: tuple[Dependency, ...] = (
    _d("furnace_oil", "Furnace oil", MATERIAL, "PKR per tonne", ("fo", "hfo")),
    _d("lng", "LNG", MATERIAL, "PKR per mmbtu", ("rlng", "gas")),
    _d("coal", "Coal", MATERIAL, "PKR per tonne", ()),
    _d("solar", "Solar equipment", MATERIAL, "PKR per watt",
       ("solar panel", "pv panel", "inverter")),
    _d("batteries", "Batteries and storage", MATERIAL, "PKR per kwh",
       ("battery", "lithium battery", "tubular battery")),
    _d("generators", "Generators", MATERIAL, "PKR per kva", ("genset", "generator")),
    _d("transformers", "Transformers and switchgear", MATERIAL, "PKR",
       ("transformer", "switchgear", "circuit breaker")),
    _d("biomass", "Biomass", MATERIAL, "PKR per tonne", ("bagasse", "rice husk")),
    _d("grid_tariff", "Grid tariff", OPERATIONAL, "PKR per unit",
       ("nepra tariff", "base tariff")),
    _d("fuel_adjustment", "Fuel cost adjustment", OPERATIONAL, "PKR per unit",
       ("fca", "fuel adjustment", "quarterly adjustment")),
    _d("plant_maintenance", "Plant operations and maintenance", OPERATIONAL, "PKR per month",
       ("plant maintenance", "o and m")),
)


TECHNOLOGY: tuple[Dependency, ...] = (
    _d("hardware", "Hardware", MATERIAL, "PKR", ("laptop", "server", "workstation")),
    _d("networking", "Networking equipment", MATERIAL, "PKR",
       ("router", "network switch", "firewall")),
    _d("peripherals", "Peripherals and accessories", MATERIAL, "PKR",
       ("monitor", "keyboard", "ups")),
    _d("cloud", "Cloud and hosting", OPERATIONAL, "USD per month",
       ("aws", "azure", "hosting", "cloud bill")),
    _d("software_licences", "Software licences", OPERATIONAL, "USD per month",
       ("software licence", "software license", "saas subscription")),
    _d("bandwidth", "Bandwidth", OPERATIONAL, "PKR per month", ("internet", "leased line")),
    _d("colocation", "Colocation and data centre", OPERATIONAL, "PKR per month",
       ("data centre", "data center", "rack space")),
    _d("salaries", "Salaries", OPERATIONAL, "PKR per month", ("payroll", "engineer salary")),
    _d("office_rent", "Office rent", OPERATIONAL, "PKR per month",
       ("office lease", "rental", "lease", "shop rent")),
)


HEALTHCARE: tuple[Dependency, ...] = (
    _d("medicines", "Medicines", MATERIAL, "PKR", ("drug", "pharmaceutical")),
    _d("active_ingredient", "Active pharmaceutical ingredients", MATERIAL, "PKR per kg",
       ("active pharmaceutical ingredient", "api ingredient", "bulk drug")),
    _d("medical_equipment", "Medical equipment", MATERIAL, "PKR", ("devices", "diagnostics")),
    _d("oxygen", "Medical oxygen", MATERIAL, "PKR per cylinder", ()),
    _d("consumables", "Consumables", MATERIAL, "PKR", ("syringes", "gloves", "ppe")),
    _d("reagents", "Lab reagents and test kits", MATERIAL, "PKR",
       ("reagent", "test kit", "diagnostic kit")),
    _d("surgical", "Surgical instruments", MATERIAL, "PKR",
       ("surgical instrument", "sutures", "implants")),
    _d("waste_disposal", "Medical waste disposal", OPERATIONAL, "PKR per month",
       ("hospital waste", "biohazard disposal")),
    _d("equipment_service", "Equipment service contracts", OPERATIONAL, "PKR per year",
       ("service contract", "calibration")),
    _d("clinic_rent", "Clinic and hospital rent", OPERATIONAL, "PKR per month",
       ("hospital rent", "clinic rent")),
)


FINANCIAL: tuple[Dependency, ...] = (
    _d("policy_rate", "Policy rate", OPERATIONAL, "percent", ("kibor", "discount rate")),
    _d("tbill", "Treasury bill yield", OPERATIONAL, "percent",
       ("t-bill", "treasury bill", "pib", "cut-off yield")),
    _d("deposit_cost", "Cost of deposits", OPERATIONAL, "percent",
       ("deposit rate", "savings rate", "minimum deposit rate")),
    _d("branch_rent", "Branch and office rent", OPERATIONAL, "PKR per month",
       ("branch rent",)),
    _d("compliance", "Regulatory and compliance costs", OPERATIONAL, "PKR per year",
       ("compliance cost", "regulatory fee")),
    _d("core_systems", "Core systems and licensing", OPERATIONAL, "PKR per year",
       ("core banking", "system licence")),
    _d("psx", "Equity market", OPERATIONAL, "index points",
       ("kse-100", "kse 100", "psx", "100 index", "benchmark index")),
)


IMPORT_EXPORT: tuple[Dependency, ...] = (
    _d("freight", "Sea and air freight", OPERATIONAL, "USD per container",
       ("container", "shipping", "freight rate")),
    _d("customs_duty", "Customs duty", OPERATIONAL, "percent",
       ("import duty", "regulatory duty")),
    _d("port_charges", "Port and clearing charges", OPERATIONAL, "PKR per container",
       ("demurrage", "clearing", "terminal handling")),
    _d("lc_charges", "Letter of credit charges", OPERATIONAL, "percent",
       ("letter of credit", "lc opening", "lc margin")),
    _d("marine_insurance", "Marine insurance", OPERATIONAL, "percent",
       ("cargo insurance", "marine cover")),
    _d("bonded_warehousing", "Bonded warehousing", OPERATIONAL, "PKR per container",
       ("bonded warehouse", "bond store")),
    _d("inspection", "Inspection and certification", OPERATIONAL, "PKR per consignment",
       ("pre-shipment inspection", "quality inspection")),
    _d("export_rebate", "Export rebates and duty drawback", OPERATIONAL, "percent",
       ("duty drawback", "export rebate", "drawback of local taxes")),
)


#: industry slug -> the dependencies that industry typically carries.
def _shared(group: tuple[Dependency, ...], *slugs: str) -> tuple[Dependency, ...]:
    """The same dependency objects another industry already defines.

    Two industries that buy cement buy the *same* cement. Writing a second
    `_d("cement", ...)` would work by accident -- `ALL` keeps the first
    definition it sees -- right up until the two disagreed about the unit or
    an alias, at which point one industry's list and the global matcher
    would quietly be describing different things. Referencing the object
    makes that impossible rather than merely unlikely.
    """
    found = {item.slug: item for item in group}
    return tuple(found[slug] for slug in slugs)


REAL_ESTATE: tuple[Dependency, ...] = (
    # Mostly operational, which is the point of splitting this out of
    # construction. An agency buys almost nothing physical: its costs are
    # commission, marketing and the cost of money. A developer carries the
    # build cost too, so the materials are here, but second.
    _d("land", "Land", MATERIAL, "PKR per marla",
       ("plot", "plot price", "land price", "kanal", "marla")),
    *_shared(CONSTRUCTION, "cement", "steel", "bricks", "tiles", "paint"),
    _d("buyer_financing", "Buyer financing cost", OPERATIONAL, "percent",
       ("mortgage", "house financing", "home loan", "housing finance"),
       "What a buyer pays to borrow. In this trade it moves demand rather "
       "than your own costs, which is why it is listed separately from the "
       "borrowing rate every business carries."),
    # The aliases are deliberately narrow. This is a real cost line and
    # belongs on an estate agent's list, but the match terms feed the fact
    # matcher, and "capital gains tax" in a headline is a tax story rather
    # than a price for an input -- `tests/test_dependencies.py` holds that
    # line for every dependency and it is the right line. Only phrases that
    # cannot be read as general tax news are listed.
    _d("property_tax", "Property tax and transfer duty", OPERATIONAL, "percent",
       ("stamp duty", "fbr valuation", "dc rate", "property valuation")),
    _d("approvals", "Approvals and NOCs", OPERATIONAL, "PKR",
       ("noc", "approval", "building plan", "development authority")),
    _d("listing_fees", "Listing and advertising", OPERATIONAL, "PKR per month",
       ("listing fee", "portal fee", "property portal")),
    *_shared(TECHNOLOGY, "office_rent"),
)

AUTOMOTIVE: tuple[Dependency, ...] = (
    *_shared(LOGISTICS, "vehicles", "tyres", "lubricants"),
    _d("auto_parts", "Spare parts", MATERIAL, "PKR",
       ("spares", "spare parts", "components", "auto parts")),
    # Not the `batteries` the energy industry lists. That one is grid and
    # solar storage quoted per kWh; this is a lead-acid starter battery
    # quoted per unit. Same word, different goods, so a separate slug --
    # sharing one would have a solar tariff story move a car dealer.
    _d("auto_battery", "Vehicle batteries", MATERIAL, "PKR per unit",
       ("lead acid", "car battery", "starter battery")),
    _d("import_duty", "Import duty on vehicles and parts", OPERATIONAL, "percent",
       ("customs duty", "regulatory duty", "additional customs duty", "cbu duty"),
       "Most of this trade is imported outright or assembled from kits, so a "
       "duty revision reaches the forecourt before it reaches a cost sheet."),
    _d("buyer_credit", "Buyer financing cost", OPERATIONAL, "percent",
       ("auto financing", "car loan", "leasing", "car financing"),
       "What a buyer pays to borrow. In this trade it moves volume."),
    _d("showroom_rent", "Showroom rent", OPERATIONAL, "PKR per month",
       ("rental", "lease", "yard rent", "shop rent")),
    _d("registration", "Registration and token tax", OPERATIONAL, "PKR",
       ("token tax", "registration fee", "excise duty", "transfer fee")),
    _d("reconditioning", "Workshop and reconditioning", OPERATIONAL, "PKR per month",
       ("denting", "painting", "reconditioning", "detailing")),
)

FURNITURE: tuple[Dependency, ...] = (
    *_shared(CONSTRUCTION, "timber", "glass", "paint"),
    _d("board", "Board and sheet", MATERIAL, "PKR per sheet",
       ("plywood", "mdf", "chipboard", "particle board", "lasani", "veneer")),
    _d("foam", "Foam and filling", MATERIAL, "PKR per sheet",
       ("sponge", "cushioning", "polyurethane")),
    _d("upholstery", "Upholstery fabric", MATERIAL, "PKR per metre",
       ("fabric", "cloth", "velvet", "furnishing fabric")),
    _d("leather", "Leather and rexine", MATERIAL, "PKR per square foot",
       ("rexine", "faux leather", "leatherette")),
    _d("fittings", "Fittings and hardware", MATERIAL, "PKR",
       ("hinges", "handles", "channels", "screws", "furniture hardware")),
    _d("polish", "Polish and lacquer", MATERIAL, "PKR per litre",
       ("lacquer", "varnish", "thinner", "french polish")),
    _d("adhesive", "Adhesives", MATERIAL, "PKR per kg", ("glue", "bonding", "fevicol")),
    *_shared(AUTOMOTIVE, "showroom_rent"),
    _d("delivery", "Delivery and assembly", OPERATIONAL, "PKR per order",
       ("installation", "assembly", "courier")),
)


BY_INDUSTRY: dict[str, tuple[Dependency, ...]] = {
    "construction": CONSTRUCTION,
    "real_estate": REAL_ESTATE,
    "automotive": AUTOMOTIVE,
    "furniture": FURNITURE,
    "logistics": LOGISTICS,
    "manufacturing": MANUFACTURING,
    "textile": TEXTILE,
    "retail": RETAIL,
    "food_agriculture": FOOD_AGRICULTURE,
    "energy": ENERGY,
    "technology": TECHNOLOGY,
    "healthcare": HEALTHCARE,
    "financial_services": FINANCIAL,
    "import_export": IMPORT_EXPORT,
    "other": (),
}


#: How each market writes the things in this catalogue, where it differs
#: from Pakistan: the measure a price is quoted in, and the names its own
#: reporting uses. Defaults like the rest of the catalogue, not findings,
#: and no figures. `None` drops an entry for that market (an American
#: business has no "US dollar" exchange-rate cost).
MARKET_TERMS: dict[str, dict[str, dict | None]] = {
    "GB": {
        "diesel": {"aliases": ("derv", "road diesel", "red diesel", "gas oil")},
        "petrol": {"aliases": ("unleaded",)},
        "electricity": {"unit": "per kWh", "aliases": ("energy price cap", "energy bills")},
        "labour": {"unit": "per hour", "aliases": ("national living wage", "national minimum wage")},
        "policy_rate": {"aliases": ("bank rate",)},
        "taxes": {"aliases": ("vat", "fuel duty", "import duty", "business rates")},
    },
    "IE": {
        "diesel": {"aliases": ("green diesel", "marked gas oil")},
        "petrol": {"aliases": ("unleaded",)},
        "electricity": {"unit": "per kWh"},
        "labour": {"unit": "per hour", "aliases": ("national minimum wage",)},
        "policy_rate": {"aliases": ("ecb rate", "deposit facility rate")},
        "taxes": {"aliases": ("vat", "excise", "carbon tax")},
    },
    "AU": {
        "petrol": {"aliases": ("unleaded", "ulp", "e10")},
        "electricity": {"unit": "per kWh", "aliases": ("default market offer",)},
        "labour": {"unit": "per hour", "aliases": ("award wage", "national minimum wage")},
        "policy_rate": {"aliases": ("cash rate",)},
        "taxes": {"aliases": ("gst", "fuel excise")},
    },
    "US": {
        "diesel": {"unit": "per gallon"},
        "petrol": {"label": "Gasoline", "unit": "per gallon", "aliases": ("gasoline", "gas prices", "unleaded")},
        "electricity": {"unit": "per kWh"},
        "labour": {"unit": "per hour", "aliases": ("minimum wage",)},
        "policy_rate": {"aliases": ("federal funds rate", "fed funds rate")},
        "taxes": {"aliases": ("tariff", "tariffs", "sales tax", "excise")},
        "usd_pkr": None,
    },
    "BD": {
        "petrol": {"aliases": ("octane",)},
        "policy_rate": {"aliases": ("repo rate",)},
        "taxes": {"aliases": ("vat", "supplementary duty", "customs duty")},
    },
    "KE": {
        "petrol": {"aliases": ("super petrol",)},
        "electricity": {"unit": "per kWh"},
        "policy_rate": {"aliases": ("central bank rate",)},
        "taxes": {"aliases": ("vat", "excise duty")},
    },
}

#: Names that are Pakistani usage and mean something else elsewhere: "FED"
#: is Pakistan's federal excise duty and America's central bank; KIBOR and
#: regulatory duty exist only in Pakistan.
PAKISTAN_ONLY_ALIASES = frozenset({"fed", "kibor", "regulatory duty", "sariya", "ravi sand", "chenab sand"})


def localise(item: Dependency, country: str | None) -> Dependency | None:
    """One entry as a business in `country` would write it. None drops it."""
    from dataclasses import replace

    from app import countries

    code = (country or "PK").strip().upper()
    if code == "PK":
        return item
    terms = MARKET_TERMS.get(code, {})
    if item.slug in terms and terms[item.slug] is None:
        return None
    override = terms.get(item.slug) or {}
    currency = countries.by_code(code).currency
    unit = item.unit
    if "unit" in override:
        unit = f"{currency} {override['unit']}"
    elif unit.startswith("PKR"):
        unit = currency + unit[3:]
    aliases = tuple(alias for alias in item.aliases if alias not in PAKISTAN_ONLY_ALIASES)
    if item.slug == "usd_pkr":
        aliases = tuple(alias.replace("pkr", currency.lower()) for alias in aliases)
    aliases = tuple(dict.fromkeys((*aliases, *override.get("aliases", ()))))
    return replace(item, label=override.get("label", item.label), unit=unit, aliases=aliases)


def for_industry(slug: str | None, country: str | None = None) -> list[Dependency]:
    """The default dependency list for an industry, materials first, as a
    business in `country` writes it (Pakistan when not given).

    Universal costs are appended rather than interleaved: a reader scanning
    for what they *buy* should not have to step over electricity to find
    cement.
    """
    specific = BY_INDUSTRY.get((slug or "").strip().lower(), ())
    seen = {item.slug for item in specific}
    universal = [item for item in UNIVERSAL if item.slug not in seen]

    materials = [item for item in specific if item.category == MATERIAL]
    operational = [item for item in specific if item.category == OPERATIONAL]
    listed = [localise(item, country) for item in (*materials, *operational, *universal)]
    return [item for item in listed if item is not None]


#: Every dependency in the catalogue, by slug. Several industries share an
#: entry -- steel belongs to construction and manufacturing -- and the first
#: definition wins, which is fine because they agree.
ALL: dict[str, Dependency] = {}
for _group in (*BY_INDUSTRY.values(), UNIVERSAL):
    for _item in _group:
        ALL.setdefault(_item.slug, _item)


def get(slug: str) -> Dependency | None:
    return ALL.get((slug or "").strip().lower())


_SPLIT = re.compile(r"[^a-z0-9]+")


def _words(text: str) -> list[str]:
    return [part for part in _SPLIT.split(text.lower()) if part]


#: Every entry's terms, split into words once. `match_all` used to split
#: every alias of every entry with a regex on every call -- a hundred
#: thousand splits to draw one dependencies page, and over a second of
#: it, for a catalogue that never changes after import.
_TERMS: tuple[tuple[Dependency, tuple[tuple[str, frozenset[str], int], ...]], ...] = tuple(
    (
        item,
        tuple(
            (term, frozenset(words), len(words))
            for term in item.match_terms
            if term and (words := _words(term))
        ),
    )
    for item in ALL.values()
)


def match_all(commodity: str | None) -> tuple[Dependency, ...]:
    """Every catalogue entry a figure from an article could be about.

    Cached on the normalised wording: the same twenty commodities arrive a
    few hundred times per page, and the answer for a wording cannot change
    while the process runs.
    """
    if not commodity:
        return ()
    needle = " ".join(_words(commodity.replace("_", " ")))
    if not needle:
        return ()
    return _match_needle(needle)


@functools.lru_cache(maxsize=4096)
def _match_needle(needle: str) -> tuple[Dependency, ...]:
    """Every catalogue entry a figure from an article could be about.

    The model records what the article wrote -- "high speed diesel", "sariya",
    "Margalla crush" -- so matching is on the alias list rather than the slug.

    **Matching is on whole words, and an exact match always wins.** The first
    version scored by alias length and compared with a raw substring test,
    which sent every cement price to steel: "reinfor*cement* bar" contains
    "cement", and seventeen characters beat six. The same shape of bug had
    already put a story about *capital* gains tax in front of a healthcare
    business through a three-letter alias. Substring matching across word
    boundaries is not worth what it costs.

    **A tie returns both.** Some words genuinely name two things: "LNG" is a
    fuel to a haulier and a product to a power plant, and "copper wire" is
    copper to a manufacturer and electrical supplies to a builder. Picking one
    winner would mean a price silently went to a slug the reader's list does
    not contain, and they would see "no observations yet" over a figure we
    hold. They do not share a list, so both can have it.
    """
    needle_words = frozenset(needle.split(" "))

    exact: list[Dependency] = []
    best_score = (0, 0)
    near: list[Dependency] = []

    for item, terms in _TERMS:
        item_score = (0, 0)
        for term, term_words, size in terms:
            # Tier 1: the same thing, written the same way.
            if term == needle:
                item_score = max(item_score, (2, size))
                continue

            # Tier 2: every word of one appears in the other, as a word. This
            # is what links "diesel" to "high speed diesel" without letting
            # "cement" reach "reinforcement".
            if term_words <= needle_words or needle_words <= term_words:
                item_score = max(item_score, (1, size))

        if item_score[0] == 2:
            exact.append(item)
        elif item_score[0] == 1 and not exact:
            if item_score > best_score:
                best_score, near = item_score, [item]
            elif item_score == best_score:
                near.append(item)

    return tuple(exact or near)


def match_fact(commodity: str | None) -> Dependency | None:
    """The single best entry for a figure, for seeding and for naming.

    Where a term names two things this returns the first, which is stable but
    arbitrary. Anything deciding whether a price belongs to somebody's
    dependency should ask `match_all` instead.
    """
    found = match_all(commodity)
    return found[0] if found else None

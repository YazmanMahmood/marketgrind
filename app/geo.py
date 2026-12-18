"""Cities and the areas inside them, per market, and the pick-lists a form
can offer instead of a box to type in.

Three facts about this table. It is a convenience, not a constraint: a
business in Nooriabad or Hub is not made to pick Karachi, and anything
typed that is not here is kept exactly as typed. It is served over the
wire (`GET /api/v1/geo`) rather than copied into TypeScript, so there is
one copy. And an area is stored the same way a city is -- as a place the
reader operates in -- because the matcher reads places out of articles
and "Korangi" or "Jebel Ali" is as much a place as "Karachi" is.

The sub-industries, customer types and challenges are the same kind of
thing for the operating-model step: what people in that trade actually
say when asked, offered as choices so that the third screen of onboarding
is clicking rather than composing.
"""

from __future__ import annotations

from app import countries

#: Cities worth offering per market, biggest first. A reader whose city is
#: missing types it and nothing is lost.
CITIES: dict[str, tuple[str, ...]] = {
    "PK": (
        "Karachi", "Lahore", "Faisalabad", "Rawalpindi", "Islamabad", "Gujranwala",
        "Multan", "Sialkot", "Peshawar", "Quetta", "Hyderabad", "Sukkur", "Gujrat",
        "Sargodha", "Bahawalpur", "Sheikhupura",
    ),
    "SA": (
        "Riyadh", "Jeddah", "Dammam", "Khobar", "Makkah", "Madinah", "Jubail", "Yanbu",
        "Tabuk", "Abha",
    ),
    "AE": (
        "Dubai", "Abu Dhabi", "Sharjah", "Ajman", "Ras Al Khaimah", "Fujairah", "Al Ain",
        "Umm Al Quwain",
    ),
    "QA": ("Doha", "Al Wakrah", "Al Khor", "Mesaieed", "Lusail", "Al Rayyan"),
    "OM": ("Muscat", "Salalah", "Sohar", "Nizwa", "Sur", "Duqm"),
    "KW": ("Kuwait City", "Hawalli", "Farwaniya", "Ahmadi", "Jahra"),
    "BH": ("Manama", "Muharraq", "Riffa", "Sitra", "Hamad Town", "Isa Town"),
    # Defined, not launched (app/countries.py). Offered only once their
    # sources exist; listed now so onboarding has a city to default a
    # timezone from on the day they are.
    "GB": (
        "London", "Manchester", "Birmingham", "Leeds", "Glasgow", "Edinburgh", "Bristol",
        "Liverpool", "Sheffield", "Cardiff", "Belfast", "Newcastle",
    ),
    "IE": ("Dublin", "Cork", "Limerick", "Galway", "Waterford"),
    "AU": (
        "Sydney", "Melbourne", "Brisbane", "Perth", "Adelaide", "Gold Coast", "Canberra",
        "Newcastle", "Hobart", "Darwin",
    ),
    "US": (
        "New York", "Los Angeles", "Chicago", "Houston", "Phoenix", "Philadelphia",
        "San Antonio", "San Diego", "Dallas", "San Jose", "Austin", "Seattle", "Denver",
        "Boston", "Atlanta", "Miami",
    ),
    "DE": ("Berlin", "Hamburg", "Munich", "Cologne", "Frankfurt", "Stuttgart", "Düsseldorf", "Leipzig"),
    "FR": ("Paris", "Marseille", "Lyon", "Toulouse", "Nice", "Nantes", "Strasbourg", "Bordeaux", "Lille"),
    "NL": ("Amsterdam", "Rotterdam", "The Hague", "Utrecht", "Eindhoven"),
}

#: The zone a city keeps, where the country has more than one. A city not
#: listed takes its country's default; every other market has one zone.
CITY_TIMEZONES: dict[str, str] = {
    # Australia
    "Sydney": "Australia/Sydney", "Canberra": "Australia/Sydney", "Newcastle": "Australia/Sydney",
    "Melbourne": "Australia/Melbourne", "Brisbane": "Australia/Brisbane",
    "Gold Coast": "Australia/Brisbane", "Perth": "Australia/Perth",
    "Adelaide": "Australia/Adelaide", "Hobart": "Australia/Hobart", "Darwin": "Australia/Darwin",
    # United States
    "New York": "America/New_York", "Philadelphia": "America/New_York",
    "Boston": "America/New_York", "Atlanta": "America/New_York", "Miami": "America/New_York",
    "Chicago": "America/Chicago", "Houston": "America/Chicago", "San Antonio": "America/Chicago",
    "Dallas": "America/Chicago", "Austin": "America/Chicago", "Denver": "America/Denver",
    "Phoenix": "America/Phoenix", "Los Angeles": "America/Los_Angeles",
    "San Diego": "America/Los_Angeles", "San Jose": "America/Los_Angeles",
    "Seattle": "America/Los_Angeles",
}


def timezone_for(country_code: str | None, city: str | None) -> str:
    """The zone a business in this city keeps, else its country's default.

    Newcastle is in both Britain and Australia, which is why the country is
    asked first: a city's zone is consulted only when it lies in a country
    that has more than one.
    """
    country = countries.by_code(country_code)
    if len(country.all_timezones) > 1 and city:
        wanted = city.strip().lower()
        for name, zone in CITY_TIMEZONES.items():
            if name.lower() == wanted and zone in country.all_timezones:
                return zone
    return country.timezone

#: The industrial estates, trade districts and commercial areas a business
#: is likely to be in. Keyed by city; a city with no entry simply offers
#: none.
AREAS: dict[str, tuple[str, ...]] = {
    # Pakistan
    "Karachi": (
        "SITE", "Korangi Industrial Area", "Landhi Industrial Area", "Port Qasim",
        "North Karachi Industrial Area", "Federal B Area", "Saddar", "Clifton", "DHA",
        "Gulshan-e-Iqbal", "Orangi Town", "Shershah",
    ),
    "Lahore": (
        "Sundar Industrial Estate", "Quaid-e-Azam Industrial Estate (Kot Lakhpat)",
        "Ferozepur Road", "Raiwind Road", "Multan Road", "Shahdara", "Gulberg",
        "Johar Town", "DHA", "Township", "Badami Bagh",
    ),
    "Faisalabad": (
        "M-3 Industrial City", "Jaranwala Road", "Sargodha Road", "Sheikhupura Road",
        "Samundri Road", "Jhang Road", "Peoples Colony", "Ghulam Muhammad Abad",
    ),
    "Rawalpindi": ("Rawat Industrial Estate", "Raja Bazaar", "Saddar", "Chaklala", "Bahria Town"),
    "Islamabad": ("I-9 Industrial Area", "I-10 Industrial Area", "Blue Area", "G-9 Markaz", "Kahuta Triangle"),
    "Gujranwala": ("Gujranwala Industrial Estate", "GT Road", "Sialkot Road", "Small Industries Estate"),
    "Multan": ("Multan Industrial Estate", "Bosan Road", "Vehari Road", "Khanewal Road"),
    "Sialkot": ("Sialkot Export Processing Zone", "Ugoki Road", "Daska Road", "Wazirabad Road", "Kashmir Road"),
    "Peshawar": ("Hayatabad Industrial Estate", "Ring Road", "Kohat Road", "GT Road"),
    "Quetta": ("Hazar Ganji", "Sariab Road", "Industrial Estate Quetta"),
    "Hyderabad": ("SITE Hyderabad", "Kotri Industrial Area", "Latifabad", "Autobhan Road"),
    "Sukkur": ("Sukkur Industrial Estate", "Rohri", "Military Road"),
    "Sheikhupura": ("Sheikhupura Industrial Estate", "Lahore-Sheikhupura Road"),
    "Gujrat": ("Gujrat Industrial Estate", "Small Industries Estate Gujrat", "GT Road", "Rehman Shaheed Road"),
    "Sargodha": ("Sargodha Industrial Estate", "Lahore Road", "Faisalabad Road", "University Road"),
    "Bahawalpur": ("Bahawalpur Industrial Estate", "Ahmedpur Road", "Yazman Road", "Model Town"),
    # Saudi Arabia
    "Riyadh": ("2nd Industrial City", "3rd Industrial City", "Olaya", "Al Malaz", "Sulay", "Exit 18", "King Abdullah Financial District"),
    "Jeddah": ("Jeddah Industrial City", "Al Balad", "Islamic Port area", "Al Khalidiyah", "Al Rawdah"),
    "Dammam": ("1st Industrial City", "2nd Industrial City", "Dammam Port area", "Al Faisaliyah"),
    "Khobar": ("Al Khobar Corniche", "Thuqbah", "Al Rakah"),
    "Jubail": ("Jubail Industrial City", "Jubail 2"),
    "Yanbu": ("Yanbu Industrial City", "Yanbu Al Bahr"),
    "Makkah": ("Makkah Industrial City", "Al Aziziyah", "Al Shawqiyah", "Al Nuzha"),
    "Madinah": ("Madinah Industrial City", "Knowledge Economic City", "Qurban"),
    "Tabuk": ("Tabuk Industrial City", "Al Faisaliyah"),
    "Abha": ("Abha Industrial City", "Al Mansak", "Khamis Mushait Road"),
    # United Arab Emirates
    "Dubai": (
        "Jebel Ali Free Zone", "Al Quoz", "Deira", "Bur Dubai", "Dubai Industrial City",
        "Al Qusais", "Dubai Investment Park", "DIFC", "Business Bay", "Ras Al Khor",
    ),
    "Abu Dhabi": ("Mussafah (ICAD)", "KIZAD", "Al Maryah Island", "Al Mafraq", "Mussafah Industrial"),
    "Sharjah": ("Sharjah Industrial Area", "SAIF Zone", "Hamriyah Free Zone", "Al Sajaa"),
    "Ajman": ("Ajman Free Zone", "Al Jurf Industrial", "Ajman Industrial Area"),
    "Ras Al Khaimah": ("RAKEZ", "Al Ghail Industrial", "Al Hamra"),
    "Fujairah": ("Fujairah Free Zone", "Port of Fujairah", "Fujairah Industrial Area"),
    "Al Ain": ("Al Ain Industrial City", "Sanaiya"),
    "Umm Al Quwain": ("UAQ Free Trade Zone", "Umm Al Quwain Industrial Area", "Al Salamah Industrial"),
    # Qatar
    "Doha": ("Industrial Area", "West Bay", "Al Sadd", "Msheireb", "Old Airport area", "Salwa Road"),
    "Mesaieed": ("Mesaieed Industrial City",),
    "Al Wakrah": ("Hamad Port area", "Al Wakrah Industrial"),
    "Lusail": ("Lusail Marina", "Energy City"),
    "Al Khor": ("Ras Laffan Industrial City",),
    "Al Rayyan": ("New Industrial Area", "Al Gharrafa", "Education City"),
    # Oman
    "Muscat": ("Rusayl Industrial Estate", "Ruwi", "Al Khuwair", "Ghala", "Seeb", "Wadi Kabir"),
    "Sohar": ("Sohar Industrial Estate", "Sohar Port and Freezone"),
    "Salalah": ("Salalah Free Zone", "Raysut Industrial Estate"),
    "Duqm": ("Duqm Special Economic Zone",),
    "Nizwa": ("Nizwa Industrial Estate",),
    "Sur": ("Sur Industrial Estate", "Qalhat"),
    # Kuwait
    "Kuwait City": ("Shuwaikh Industrial Area", "Sharq", "Mirqab", "Al Rai"),
    "Ahmadi": ("Shuaiba Industrial Area", "Mina Abdullah", "Fahaheel"),
    "Farwaniya": ("Sabhan Industrial Area", "Ardiya Industrial"),
    "Jahra": ("Amghara Industrial Area",),
    "Hawalli": ("Salmiya", "Hawalli commercial"),
    # Bahrain
    "Manama": ("Seef", "Diplomatic Area", "Mina Salman", "Bahrain Financial Harbour"),
    "Sitra": ("Sitra Industrial Area",),
    "Muharraq": ("Hidd Industrial Area", "Bahrain International Airport area"),
    "Hamad Town": ("Salman Industrial City (BIIP)",),
    "Riffa": ("Riffa commercial",),
    "Isa Town": ("Isa Town commercial", "Isa Town Gate"),
}

#: What a business in each industry usually is, offered as a list.
SUB_INDUSTRIES: dict[str, tuple[str, ...]] = {
    "construction": (
        "General contracting", "Building materials dealer", "Cement and concrete",
        "Steel and rebar", "Tiles and sanitary", "Paints and chemicals", "Glass and aluminium",
        "Electrical and plumbing contracting", "Roads and infrastructure",
    ),
    "real_estate": (
        "Property development", "Brokerage and agency", "Property management",
        "Housing society", "Commercial leasing",
    ),
    "automotive": (
        "New car dealership", "Used car trading", "Motorcycle dealing", "Auto parts and spares",
        "Tyres and batteries", "Workshop and service", "Commercial vehicles",
    ),
    "furniture": (
        "Wooden furniture", "Office furniture", "Sofas and upholstery", "Mattresses and foam",
        "Kitchens and cabinets", "Home decor and furnishing",
    ),
    "logistics": (
        "Trucking and haulage", "Courier and parcel", "Freight forwarding", "Customs clearing",
        "Warehousing", "Cold chain", "Fleet and ride-hailing",
    ),
    "manufacturing": (
        "Engineering and fabrication", "Plastics and packaging", "Chemicals",
        "Electrical goods and appliances", "Paper and printing", "Leather goods",
        "Sports goods", "Surgical instruments", "Ceramics and glass",
    ),
    "food_agriculture": (
        "Rice milling", "Flour milling", "Sugar", "Dairy", "Poultry and livestock",
        "Edible oil and ghee", "Fruit and vegetable trading", "Restaurants and catering",
        "Packaged foods", "Seeds and fertiliser",
    ),
    "retail": (
        "Grocery and general store", "Electronics", "Clothing and fashion", "Pharmacy",
        "E-commerce", "Mobile phones", "Hardware",
    ),
    "textile": (
        "Spinning", "Weaving", "Knitting and hosiery", "Dyeing and processing",
        "Garments and apparel", "Home textiles", "Denim", "Towels", "Yarn trading",
        "Fabric trading",
    ),
    "energy": (
        "Solar", "Fuel station", "LPG and gas distribution", "Power generation",
        "Oil and lubricants", "Electrical equipment",
    ),
    "technology": (
        "Software services", "IT hardware", "Telecom", "E-commerce platform", "Fintech",
        "Digital marketing",
    ),
    "healthcare": (
        "Hospital and clinic", "Pharmaceuticals", "Medical devices and supplies",
        "Diagnostics and labs", "Pharmacy chain",
    ),
    "financial_services": (
        "Microfinance", "Insurance", "Brokerage", "Leasing", "Fintech and payments",
        "Exchange company",
    ),
    "import_export": (
        "Importer and distributor", "Exporter", "Indenting agent", "Trading house",
        "Commodity trading",
    ),
}

#: Who a business sells to.
CUSTOMER_TYPES: tuple[str, ...] = (
    "Export buyers abroad", "Local brands and manufacturers", "Wholesalers and distributors",
    "Retailers and shops", "Consumers directly", "Government and public sector",
    "Contractors and builders", "Corporate clients", "Online marketplaces",
)

#: What keeps an owner awake. Each is a thing the feed can actually watch.
CHALLENGES: tuple[str, ...] = (
    "Rising input costs", "Energy and gas costs", "Currency volatility",
    "Late payments and cash flow", "Access to financing", "Taxes and compliance",
    "Import duties and customs delays", "Competition and pricing pressure",
    "Finding skilled staff", "Logistics and transport costs", "Regulatory uncertainty",
    "Demand slowdown",
)


def cities_for(country_code: str | None) -> tuple[str, ...]:
    return CITIES.get(countries.by_code(country_code).code, ())


def areas_for(city: str | None) -> tuple[str, ...]:
    if not city:
        return ()
    wanted = city.strip().lower()
    for name, areas in AREAS.items():
        if name.lower() == wanted:
            return areas
    return ()


def payload() -> dict:
    """Everything the onboarding form offers, in one answer."""
    return {
        "countries": [
            {
                "code": country.code,
                "name": country.name,
                "currency": country.currency_label,
                "cities": [
                    {"name": city, "areas": list(areas_for(city))}
                    for city in cities_for(country.code)
                ],
            }
            for country in countries.launched_countries()
        ],
        # Camel-cased by hand: this is a plain dict, not one of the API's
        # Pydantic models, so nothing renames the keys on the way out.
        "subIndustries": {slug: list(items) for slug, items in SUB_INDUSTRIES.items()},
        "customerTypes": list(CUSTOMER_TYPES),
        "challenges": list(CHALLENGES),
    }

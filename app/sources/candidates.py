"""The sources to investigate, taken verbatim from the project brief.

Two lists, and the distinction between them matters.

CANDIDATES holds the sources whose domain was given explicitly. Those are the
ones the verification command probes.

NEEDS_DOMAIN holds the sources named in the brief *without* a domain -- "Daily
Pakistan", "the Rawalpindi chamber", "PhoneWorld". These are deliberately not
guessed. Picking a plausible-looking .pk address and discovering months later
that it was a different organisation, or a parked domain, is exactly the kind
of invented source the brief rules out. They are printed in the report as
awaiting confirmation, and nothing is collected from them until a real domain
is supplied.
"""

from __future__ import annotations

from app.models.enums import Category as C

#: (domain, name, tier, category, credibility)
#:
#: Credibility feeds urgency scoring and decides which outlet leads a story
#: when several cover it. Official regulators sit highest because they *are*
#: the event -- an OGRA notification is the fuel price, not a report of it.
CANDIDATES: list[tuple[str, str, str, C, int]] = [
    # -- Tier 1: official and regulatory ------------------------------------
    ("sbp.org.pk", "State Bank of Pakistan", "1", C.BANKING, 100),
    ("fbr.gov.pk", "Federal Board of Revenue", "1", C.TAX, 100),
    ("customs.gov.pk", "Pakistan Customs", "1", C.TRADE, 100),
    ("secp.gov.pk", "Securities and Exchange Commission", "1", C.ECONOMY, 100),
    ("psx.com.pk", "Pakistan Stock Exchange", "1", C.ECONOMY, 100),
    ("finance.gov.pk", "Ministry of Finance", "1", C.ECONOMY, 100),
    ("commerce.gov.pk", "Ministry of Commerce", "1", C.TRADE, 100),
    ("pbs.gov.pk", "Pakistan Bureau of Statistics", "1", C.ECONOMY, 100),
    ("ogra.org.pk", "Oil and Gas Regulatory Authority", "1", C.ENERGY, 100),
    ("nepra.org.pk", "NEPRA", "1", C.ENERGY, 100),
    ("pta.gov.pk", "Pakistan Telecommunication Authority", "1", C.TECH, 100),
    ("invest.gov.pk", "Board of Investment", "1", C.ECONOMY, 95),
    ("sifc.gov.pk", "Special Investment Facilitation Council", "1", C.ECONOMY, 95),
    ("nha.gov.pk", "National Highway Authority", "1", C.LOGISTICS, 95),
    ("nhmp.gov.pk", "National Highways and Motorway Police", "1", C.LOGISTICS, 95),
    ("ndma.gov.pk", "National Disaster Management Authority", "1", C.LOGISTICS, 95),
    ("pmd.gov.pk", "Pakistan Meteorological Department", "1", C.LOGISTICS, 95),
    ("kpt.gov.pk", "Karachi Port Trust", "1", C.LOGISTICS, 95),
    ("pqa.gov.pk", "Port Qasim Authority", "1", C.LOGISTICS, 95),
    ("pmo.gov.pk", "Prime Minister's Office", "1", C.ECONOMY, 95),
    ("cabinet.gov.pk", "Cabinet Division", "1", C.ECONOMY, 95),

    # -- Tier 1b: tenders ----------------------------------------------------
    ("ppra.org.pk", "PPRA (federal)", "1b", C.OTHER, 100),
    ("eprocure.gov.pk", "EPADS e-procurement", "1b", C.OTHER, 100),
    ("eproc.punjab.gov.pk", "Punjab e-procurement", "1b", C.OTHER, 100),
    ("ppra.sindh.gov.pk", "Sindh PPRA", "1b", C.OTHER, 100),
    ("ppra.kp.gov.pk", "Khyber Pakhtunkhwa PPRA", "1b", C.OTHER, 100),
    ("ppra.balochistan.gov.pk", "Balochistan PPRA", "1b", C.OTHER, 100),

    # -- Tier 2: major business and English press ---------------------------
    ("brecorder.com", "Business Recorder", "2", C.ECONOMY, 90),
    ("dawn.com", "Dawn", "2", C.ECONOMY, 90),
    ("tribune.com.pk", "The Express Tribune", "2", C.ECONOMY, 85),
    ("thenews.com.pk", "The News International", "2", C.ECONOMY, 85),
    ("profit.pakistantoday.com.pk", "Profit by Pakistan Today", "2", C.ECONOMY, 85),
    ("pakistantoday.com.pk", "Pakistan Today", "2", C.ECONOMY, 75),
    ("nation.com.pk", "The Nation", "2", C.ECONOMY, 75),
    ("dailytimes.com.pk", "Daily Times", "2", C.ECONOMY, 75),
    ("pakobserver.net", "Pakistan Observer", "2", C.ECONOMY, 70),
    ("thefridaytimes.com", "The Friday Times", "2", C.ECONOMY, 70),
    ("mettisglobal.news", "Mettis Global", "2", C.ECONOMY, 85),
    ("propakistani.pk", "ProPakistani", "2", C.TECH, 75),

    # -- Tier 3: TV and digital ----------------------------------------------
    ("geo.tv", "Geo News", "3", C.OTHER, 70),
    ("arynews.tv", "ARY News", "3", C.OTHER, 65),
    ("samaa.tv", "Samaa TV", "3", C.OTHER, 65),
    ("dunyanews.tv", "Dunya News", "3", C.OTHER, 65),
    ("express.pk", "Express News", "3", C.OTHER, 65),
    ("aajnews.tv", "Aaj News", "3", C.OTHER, 65),
    ("bolnews.com", "Bol News", "3", C.OTHER, 60),
    ("92newschannel.com", "92 News", "3", C.OTHER, 60),
    ("humnews.pk", "Hum News", "3", C.OTHER, 60),

    # -- Tier 3b: Urdu press (stays disabled until Groq's Urdu is reviewed) --
    ("jang.com.pk", "Daily Jang", "3b", C.OTHER, 70),
    ("nawaiwaqt.com.pk", "Nawa-i-Waqt", "3b", C.OTHER, 65),
    ("bbc.com", "BBC Urdu", "3b", C.OTHER, 85),

    # -- Tier 4: industry bodies ---------------------------------------------
    ("fpcci.org.pk", "FPCCI", "4", C.TRADE, 80),
    ("kcci.com.pk", "Karachi Chamber of Commerce", "4", C.TRADE, 75),
    ("lcci.com.pk", "Lahore Chamber of Commerce", "4", C.TRADE, 75),

    # -- Tier 5: sector and tech ---------------------------------------------
    ("techjuice.pk", "TechJuice", "5", C.TECH, 60),
]


#: Named in the brief without a domain. Not guessed -- see the module docstring.
NEEDS_DOMAIN: list[tuple[str, str]] = [
    ("Daily Pakistan", "3b"),
    ("Express Urdu", "3b"),
    ("Geo Urdu section", "3b"),
    ("ARY Urdu section", "3b"),
    ("Dunya Urdu section", "3b"),
    ("Rawalpindi Chamber of Commerce", "4"),
    ("Sialkot Chamber of Commerce", "4"),
    ("Faisalabad Chamber of Commerce", "4"),
    ("APTMA (textile mills association)", "4"),
    ("PAMA (automotive manufacturers)", "4"),
    ("APCMA (cement manufacturers)", "4"),
    ("ABAD (builders and developers)", "4"),
    ("PAAPAM (auto parts manufacturers)", "4"),
    ("Rice Exporters Association (REAP)", "4"),
    ("PASHA (software houses)", "4"),
    ("Forex Association of Pakistan", "4"),
    ("PhoneWorld", "5"),
    ("WePakistan", "5"),
    ("Pakistan Economist", "5"),
    ("Herald", "5"),
]


#: Section paths worth trying in addition to the site-wide feed, because the
#: business desk is what this product cares about. Probed before the generic
#: paths, and only for sites where a business section is likely to exist.
SECTION_HINTS: dict[str, list[str]] = {
    "brecorder.com": ["/feeds/markets", "/feeds/business-finance", "/feeds/latest-news"],
    "dawn.com": ["/feeds/business", "/feeds/home"],
    "tribune.com.pk": ["/feed/business", "/feed/home"],
    "thenews.com.pk": ["/rss/1/8", "/rss/1/1"],
    "geo.tv": ["/rss/1/11", "/rss/1/1"],
    "nation.com.pk": ["/feed/business", "/feed"],
    "pakistantoday.com.pk": ["/category/business/feed/"],
    "profit.pakistantoday.com.pk": ["/feed/"],
    "propakistani.pk": ["/feed/"],
    "dailytimes.com.pk": ["/category/business/feed/"],
    "samaa.tv": ["/feed/", "/money/feed/"],
    "bbc.com": ["/urdu/index.xml"],
}


#: Google News RSS, used in Tier 6 to follow a specific tracked company.
#: The format is confirmed working; the query is filled in per company.
#: Kept here rather than hardcoded in the collector so there is one place to
#: change if Google alters it.
GOOGLE_NEWS_RSS = (
    "https://news.google.com/rss/search?q={query}&hl=en-PK&gl=PK&ceid=PK:en"
)

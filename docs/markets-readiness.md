# Market readiness, 19 December 2026

Stage 4 of the international brief. No market here is launched
(`launched=False` in `app/countries.py`); each is left ready to launch, or
says what it still needs. Launching a market means: set `launched=True`,
switch its sources on in `config/sources.yaml` (they are off so that no
paid analysis runs before a launch is chosen), and sync sources.

What every market already has: currency, number and date formatting, its
own clock and time zones, a dependency catalogue in its own currency and
terms (`app/business/catalogue.py`, MARKET_TERMS), and links to its official
company register on each company's page (`web/lib/registries.ts`).

| Market | Verified sources (off until launch) | Official calendar | Registry | Readiness |
|---|---|---|---|---|
| United Kingdom | HM Treasury, HMRC, DESNZ, DBT (GOV.UK Atom, OGL v3); ONS release calendar (OGL v3); Bank of England news (headline, link, own summary only); legislation.gov.uk regulations (on, OGL v3); Find a Tender (on, OGL v3) | Bank of England MPC, ONS CPI | Companies House search link (checked) | **Ready.** Business press is missing: BBC's terms need permission for business use of RSS. Companies House API needs a free key. |
| Australia | Australian Bureau of Statistics media releases (HTML listing; CC BY 4.0) | ABS CPI, Jan–May 2027 | ABN Lookup search link (checked) | **Ready, thin.** One official source. RBA feed answered tonight but its copyright page refuses us, so it is left out until read. AusTender and ACCC refused a named client. |
| Ireland | Central Statistics Office press releases (HTML listing; CC BY 4.0) | none yet (CSO calendar refuses a named client) | CRO named, not confirmed | **Ready, thin.** One official source. RTÉ's RSS is personal and non-commercial only. |
| United States | Federal Reserve press releases, BLS latest releases, EIA Today in Energy (public domain) | FOMC decisions 2027; BLS CPI releases 2027 | SEC EDGAR link (not confirmed: the SEC refuses automated checks) | **Ready.** EIA's price API and SAM.gov need free keys; EDGAR's API asks for a named contact address. |
| Bangladesh | none | none | RJSC named; its site did not answer | **Not ready.** The Business Standard publishes a working feed but no terms page; the Daily Star forbids commercial use; Bangladesh Bank's feed is empty; BBS was not reachable. |
| Kenya | none | none | Business Registration Service (search needs eCitizen) | **Not ready.** The Central Bank of Kenya feed works but its site's terms could not be loaded; KNBS failed a certificate check; EPRA timed out; Business Daily and The Star forbid this use. |

Not covered tonight, as the brief allowed: Germany, France and the
Netherlands remain defined, not launched, with no sources added.

/**
 * Official company registers, by market, as links a reader opens themselves.
 *
 * We never read these registers from the server: several need a key or an
 * account we do not hold (Companies House API, ABN Lookup web services, SEC
 * EDGAR asks for a named contact), and a person searching by hand needs
 * none of that. `checked` says whether the address answered when it was
 * tried on 19 December 2026; where it did not, the register is still named
 * so the reader knows where to look.
 */
export interface Registry {
  country: string;
  name: string;
  /** Where a search for this name goes, or the register's home page. */
  url: (name: string) => string;
  searchable: boolean;
  checked: boolean;
  note?: string;
}

const q = encodeURIComponent;

export const REGISTRIES: Registry[] = [
  {
    country: "GB",
    name: "Companies House",
    url: (name) => `https://find-and-update.company-information.service.gov.uk/search/companies?q=${q(name)}`,
    searchable: true,
    checked: true,
  },
  {
    country: "AU",
    name: "ABN Lookup",
    url: (name) => `https://abr.business.gov.au/Search/ResultsActive?SearchText=${q(name)}`,
    searchable: true,
    checked: true,
  },
  {
    country: "IE",
    name: "Companies Registration Office (CORE)",
    url: () => "https://core.cro.ie/",
    searchable: false,
    checked: false,
    note: "Its site refuses automated checks, so the address could not be confirmed from here.",
  },
  {
    country: "US",
    name: "SEC EDGAR",
    url: (name) => `https://www.sec.gov/cgi-bin/browse-edgar?company=${q(name)}&owner=include&count=40`,
    searchable: true,
    checked: false,
    note: "Listed companies only. The SEC refuses automated checks, so the address could not be confirmed from here.",
  },
  {
    country: "KE",
    name: "Business Registration Service",
    url: () => "https://brs.go.ke/",
    searchable: false,
    checked: true,
    note: "Searching needs an eCitizen account.",
  },
  {
    country: "BD",
    name: "Registrar of Joint Stock Companies and Firms",
    url: () => "https://www.roc.gov.bd/",
    searchable: false,
    checked: false,
    note: "Its site did not answer when checked.",
  },
];

/** The registers for the markets a business follows, in that order. */
export function registriesFor(markets: string[]): Registry[] {
  const wanted = markets.map((code) => code.toUpperCase());
  return wanted.flatMap((code) => REGISTRIES.filter((row) => row.country === code));
}

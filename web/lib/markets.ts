/**
 * How each market writes money and dates. A mirror of `app/countries.py`.
 *
 * Two copies in two languages is a real cost, paid deliberately: the browser
 * formats amounts that never pass through a template, so it needs the rules
 * locally. What makes it safe is that it is *guarded* rather than merely
 * documented — `tests/test_countries.py` parses this file and fails if it
 * disagrees with the Python table, and `tests/fixtures/money.json` holds
 * both runtimes to the same output strings.
 *
 * The locale does most of the work: `Intl.NumberFormat` knows that Germany
 * writes "1.234,56 €" and the Netherlands "€ 1.234,56". What the locale does
 * not know is the symbol this product uses — "SR" for the riyal where ICU
 * says "SAR" — so the symbol comes from here and is placed where the locale
 * puts it. The grouping is the other thing worth attention: lakh and crore
 * are the South Asian numbering system, not a property of the rupee, and
 * "SR 1.2 crore" to a reader in Riyadh would be a symbol swap that changed
 * nothing.
 */

export type Grouping = "south_asian" | "western";
export type DateOrder = "dmy" | "mdy";

export type Market = {
  /** ISO 3166-1 alpha-2. */
  country: string;
  /** ISO 4217. */
  currency: string;
  /** What a price is written with here. */
  symbol: string;
  /** Decimal places in the currency: three for the Gulf dinars. */
  minorUnits: number;
  grouping: Grouping;
  /** BCP 47, for `Intl`. Content stays in English; only numbers follow it. */
  locale: string;
  dateOrder: DateOrder;
};

export const MARKETS: Record<string, Market> = {
  PK: { country: "PK", currency: "PKR", symbol: "Rs", minorUnits: 2, grouping: "south_asian", locale: "en-PK", dateOrder: "dmy" },
  SA: { country: "SA", currency: "SAR", symbol: "SR", minorUnits: 2, grouping: "western", locale: "en-SA", dateOrder: "dmy" },
  AE: { country: "AE", currency: "AED", symbol: "AED", minorUnits: 2, grouping: "western", locale: "en-AE", dateOrder: "dmy" },
  QA: { country: "QA", currency: "QAR", symbol: "QR", minorUnits: 2, grouping: "western", locale: "en-QA", dateOrder: "dmy" },
  OM: { country: "OM", currency: "OMR", symbol: "OMR", minorUnits: 3, grouping: "western", locale: "en-OM", dateOrder: "dmy" },
  KW: { country: "KW", currency: "KWD", symbol: "KD", minorUnits: 3, grouping: "western", locale: "en-KW", dateOrder: "dmy" },
  BH: { country: "BH", currency: "BHD", symbol: "BD", minorUnits: 3, grouping: "western", locale: "en-BH", dateOrder: "dmy" },
  GB: { country: "GB", currency: "GBP", symbol: "£", minorUnits: 2, grouping: "western", locale: "en-GB", dateOrder: "dmy" },
  IE: { country: "IE", currency: "EUR", symbol: "€", minorUnits: 2, grouping: "western", locale: "en-IE", dateOrder: "dmy" },
  AU: { country: "AU", currency: "AUD", symbol: "A$", minorUnits: 2, grouping: "western", locale: "en-AU", dateOrder: "dmy" },
  US: { country: "US", currency: "USD", symbol: "$", minorUnits: 2, grouping: "western", locale: "en-US", dateOrder: "mdy" },
  DE: { country: "DE", currency: "EUR", symbol: "€", minorUnits: 2, grouping: "western", locale: "de-DE", dateOrder: "dmy" },
  FR: { country: "FR", currency: "EUR", symbol: "€", minorUnits: 2, grouping: "western", locale: "fr-FR", dateOrder: "dmy" },
  NL: { country: "NL", currency: "EUR", symbol: "€", minorUnits: 2, grouping: "western", locale: "nl-NL", dateOrder: "dmy" },
  BD: { country: "BD", currency: "BDT", symbol: "Tk", minorUnits: 2, grouping: "south_asian", locale: "en-BD", dateOrder: "dmy" },
  KE: { country: "KE", currency: "KES", symbol: "KSh", minorUnits: 2, grouping: "western", locale: "en-KE", dateOrder: "dmy" },
};

export const DEFAULT_COUNTRY = "PK";
export const DEFAULT_CURRENCY = "PKR";

/** First market defined for each currency: Ireland for the euro. */
const BY_CURRENCY: Record<string, Market> = {};
for (const market of Object.values(MARKETS)) {
  BY_CURRENCY[market.currency] ??= market;
}

/**
 * The signed-in business's market, set once by the app gate when `me`
 * loads. Figures carry their own currency; this decides whose conventions
 * a shared currency is written in and which date order the pages use. Null
 * before sign-in and on the public pages, where the default stands.
 */
let viewer: string | null = null;

export function setViewerCountry(code: string | null | undefined): void {
  viewer = code && MARKETS[code.trim().toUpperCase()] ? code.trim().toUpperCase() : null;
}

export function viewerMarket(): Market {
  return (viewer && MARKETS[viewer]) || MARKETS[DEFAULT_COUNTRY];
}

/**
 * The market an amount should be written in.
 *
 * The named country when its currency is the one asked for, which is how a
 * German and an Irish business write the same euro differently; otherwise
 * the viewer's own market on the same condition; otherwise the currency's
 * first market. Falls back rather than throwing: this is on every path that
 * renders money, and a figure in a currency we do not have should still
 * render rather than blank the page.
 */
export function marketFor(currency?: string | null, country?: string | null): Market {
  const wanted = (currency ?? "").trim().toUpperCase();
  const own = country ? MARKETS[country.trim().toUpperCase()] : undefined;
  if (own && (!wanted || own.currency === wanted)) return own;
  const mine = viewerMarket();
  if (wanted && mine.currency === wanted) return mine;
  if (wanted && BY_CURRENCY[wanted]) return BY_CURRENCY[wanted];
  return own ?? MARKETS[DEFAULT_COUNTRY];
}

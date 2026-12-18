/**
 * How numbers are written. One place, because a figure formatted two ways in
 * two components is how a product stops looking deliberate.
 *
 * The rules here are carried over from the Python side, where they were
 * arrived at the hard way. Three of them exist because getting them wrong
 * shipped a visible bug:
 *
 *   - A saving is a negative band, so dropping the sign reverses its ends.
 *     `range()` orders them. This was wrong in three separate renderings
 *     before it was centralised.
 *   - Below a hundredth of a per cent, print a threshold rather than "0.00%".
 *     "The rupee strengthened 0.00%" reads as a bug.
 *   - Money gets three significant figures and an abbreviation above the
 *     market's own threshold, because every figure here is an estimate
 *     carrying a wide band and "Rs 6,192.37" claims a precision the
 *     arithmetic does not have.
 */

import { marketFor, viewerMarket, type Market } from "@/lib/markets";

/** A fraction as a percentage. 0.0123 -> "1.23%". */
export function percent(value: number | null | undefined, signed = false): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  const scaled = Math.abs(value) * 100;
  const sign = signed && value !== 0 ? (value > 0 ? "+" : "−") : "";

  if (scaled === 0) return "0%";
  if (scaled >= 10) return `${sign}${scaled.toFixed(0)}%`;
  if (scaled >= 1) return `${sign}${scaled.toFixed(1)}%`;
  if (scaled >= 0.01) return `${sign}${scaled.toFixed(2)}%`;
  return "under 0.01%";
}

/**
 * Percentage *points*, which are not percentages.
 *
 * A policy rate going from 20% to 21% rose one percentage point, not one per
 * cent. The brief asks for the two to be kept apart in the interface, and
 * the only reliable way is to never format one with the other's function.
 */
export function points(value: number | null | undefined, signed = true): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  const sign = signed && value !== 0 ? (value > 0 ? "+" : "−") : "";
  return `${sign}${Math.abs(value).toFixed(2).replace(/\.00$/, "")} pp`;
}

/**
 * An amount, written the way its own market writes it.
 *
 * The currency is the one the figure was stored with — an impact estimate
 * carries its own, a total carries the business's. Omitting it falls back to
 * rupees, which is right for every row in the database today and would have
 * stayed right up until it silently was not.
 *
 * `money` rather than `rupees`, because a function named for one currency is
 * how the assumption gets back in.
 */
export function money(
  value: number | null | undefined,
  currency?: string | null,
  country?: string | null
): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  const market = marketFor(currency, country);
  const sign = value < 0 ? "−" : "";
  const amount = Math.abs(value);

  let number: string | null = null;
  if (market.grouping === "south_asian") {
    if (amount >= 10_000_000) number = `${threeFigures(amount / 10_000_000, market)} crore`;
    else if (amount >= 100_000) number = `${threeFigures(amount / 100_000, market)} lakh`;
  } else {
    if (amount >= 1_000_000_000) number = `${threeFigures(amount / 1_000_000_000, market)}bn`;
    else if (amount >= 1_000_000) number = `${threeFigures(amount / 1_000_000, market)}m`;
  }
  if (number === null) {
    // To the nearest hundred above a thousand: the hundreds digit of an
    // estimate is already further than the arithmetic can honestly see.
    number = digits(amount >= 1000 ? Math.round(amount / 100) * 100 : Math.round(amount), market, 0);
  }
  return sign + withSymbol(number, market);
}

/**
 * An exact figure read out of an article, with its currency's minor units:
 * "Rs 272.50", "KD 1,234,567.891". Not for estimates (see `money`).
 */
export function exactMoney(
  value: number | null | undefined,
  currency?: string | null,
  country?: string | null
): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  const market = marketFor(currency, country);
  const sign = value < 0 ? "−" : "";
  return sign + withSymbol(digits(Math.abs(value), market, market.minorUnits), market);
}

/**
 * A formatter bound to one currency, for `range()`.
 *
 * `range` takes a one-argument formatter, and the currency belongs to the
 * figures rather than to the call site repeating it twice.
 */
export function moneyIn(
  currency: string | null | undefined,
  country?: string | null
): (value: number | null | undefined) => string {
  return (value) => money(value, currency, country);
}

function threeFigures(value: number, market: Market): string {
  if (value >= 10) return digits(Math.round(value), market, 0);
  return digits(Math.round(value * 10) / 10, market, 1);
}

/** A number in the market's separators with exactly `places` decimals. */
function digits(value: number, market: Market, places: number): string {
  return new Intl.NumberFormat(market.locale, {
    minimumFractionDigits: places,
    maximumFractionDigits: places,
  }).format(value);
}

/**
 * Where the locale puts the symbol, learned from `Intl` once per market: a
 * leading symbol, with or without a space; or a trailing one. The symbol
 * itself is the market's own. A letter symbol before digits takes a space,
 * as ICU's currency spacing rule gives: "Rs 6,200" and "SR 6,200" but
 * "£6,200" and "$6,200"; a trailing symbol always does: "6.200 €".
 */
const SIDES = new Map<string, { leading: boolean; spaced: boolean }>();

function withSymbol(number: string, market: Market): string {
  let side = SIDES.get(market.country);
  if (!side) {
    const parts = new Intl.NumberFormat(market.locale, {
      style: "currency",
      currency: market.currency,
    }).formatToParts(1);
    const leading = parts[0]?.type === "currency";
    side = { leading, spaced: leading && parts[1]?.type === "literal" };
    SIDES.set(market.country, side);
  }
  const { symbol } = market;
  if (side.leading) {
    const space = /[A-Za-z]$/.test(symbol) || side.spaced ? " " : "";
    return `${symbol}${space}${number}`;
  }
  return `${number} ${symbol}`;
}

/**
 * Two ends of a band, smallest first, formatted.
 *
 * Never a midpoint. The width is the uncertainty the backend went to some
 * trouble to preserve, and collapsing it here would throw that away at the
 * last possible moment.
 */
export function range(
  low: number | null | undefined,
  high: number | null | undefined,
  format: (value: number | null | undefined) => string
): string {
  if (low === null || low === undefined || high === null || high === undefined) return "—";
  const [first, second] = Math.abs(low) <= Math.abs(high) ? [low, high] : [high, low];
  return `${format(Math.abs(first))} – ${format(Math.abs(second))}`;
}

/** Whether a band is a saving rather than a cost. */
export function isSaving(low: number | null, high: number | null): boolean {
  if (low === null || high === null) return false;
  return low + high < 0;
}

/**
 * A date with no time in it, as the backend writes one: "2026-12-09".
 *
 * `new Date()` reads that form as midnight UTC, and `toLocaleDateString`
 * then writes it in the viewer's zone -- so anybody west of Greenwich is
 * shown the day before. A fact's effective date and a development's day
 * are calendar dates, not instants, and the only honest way to format one
 * is in the zone it was written in. A datetime carries its own offset and
 * is left alone: an article published at 23:30 UTC did come out on the
 * next day in Karachi.
 */
const DATE_ONLY = /^\d{4}-\d{2}-\d{2}$/;

function dateOptions(
  value: string,
  options: Intl.DateTimeFormatOptions
): Intl.DateTimeFormatOptions {
  return DATE_ONLY.test(value) ? { ...options, timeZone: "UTC" } : options;
}

/**
 * The locale dates are written in: day first everywhere, month first for a
 * business in the United States. English either way, with the month by
 * name, so "17 Dec" and "Dec 17" can never be read as the other.
 */
export function dateLocale(): string {
  return viewerMarket().dateOrder === "mdy" ? "en-US" : "en-GB";
}

export function shortDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleDateString(
    dateLocale(),
    dateOptions(value, { day: "numeric", month: "short" })
  );
}

export function fullDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleDateString(
    dateLocale(),
    dateOptions(value, { day: "numeric", month: "short", year: "numeric" })
  );
}

/** "4 hours ago". Business readers check this product in the morning. */
export function ago(value: string | null | undefined): string {
  if (!value) return "—";
  const then = new Date(value).getTime();
  if (Number.isNaN(then)) return "—";

  const minutes = Math.floor((Date.now() - then) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 30) return `${days}d ago`;
  return fullDate(value);
}

/**
 * A URL that may go into `href`, or undefined. Only http and https: the
 * addresses here come from scraped pages and model output, and React will
 * happily render `javascript:` into an anchor.
 */
export function safeHttpUrl(value: string | null | undefined): string | undefined {
  if (!value) return undefined;
  try {
    const parsed = new URL(value);
    return parsed.protocol === "http:" || parsed.protocol === "https:" ? value : undefined;
  } catch {
    return undefined;
  }
}

/** Currency codes the data carries. A pair of them is a rate, "USD/PKR". */
const CURRENCIES = new Set([
  "USD", "PKR", "EUR", "GBP", "AED", "SAR", "QAR", "OMR", "KWD", "BHD", "AUD", "CAD", "CHF",
  "CNY", "JPY", "INR", "BDT", "LKR", "NGN", "KES", "EGP", "PHP",
]);

/** Names that are initials and stay in capitals however the key spelt them. */
const ACRONYMS = new Set([
  "SBP", "PSX", "SECP", "KSE", "LNG", "LPG", "GDP", "IMF", "OGRA", "NEPRA", "FBR", "PBS", "CPI", "WPI",
  "FDI", "UAE", "US", "UK", "EU", "IT", "API", "KIBOR", "PKRV", "OPEC", "WTI", "MW", "KW",
  "FCA", "BOE", "ONS", "ECB", "FED", "SEC", "BLS", "EIA", "RBA", "ABS", "ASX", "ACCC", "CSO",
  "CBI", "VAT", "GST", "HMRC",
]);

/**
 * A label for a key: "usd_pkr" is "USD/PKR", "interest_rate_sbp" is
 * "Interest rate SBP", "price_change" is "Price change".
 *
 * Sentence case, so a label reads like the words it is; initials kept as
 * initials, so a rate pair and a regulator are recognisable; and one
 * function for every topic, commodity, kind and status, so the same thing
 * is called the same thing on every page.
 */
export function label(value: string | null | undefined): string {
  if (!value) return "";
  const words = value.trim().replace(/[_-]+/g, " ").split(/\s+/).filter(Boolean);
  if (words.length === 0) return "";
  if (words.length === 2 && words.every((w) => CURRENCIES.has(w.toUpperCase()))) {
    return `${words[0].toUpperCase()}/${words[1].toUpperCase()}`;
  }
  const cased = words.map((w) => (ACRONYMS.has(w.toUpperCase()) ? w.toUpperCase() : w.toLowerCase()));
  const first = cased[0];
  cased[0] = ACRONYMS.has(first) ? first : first.charAt(0).toUpperCase() + first.slice(1);
  return cased.join(" ");
}

/**
 * A plain figure with its unit: "308.75", "1,800 PKR per litre".
 *
 * Grouped thousands, at most two decimals and none that are zero, so a
 * price stored as 308.7500 reads as the number it is. Not for money
 * totals (see `money`) and not for percentages (see `percent`).
 */
export function figure(value: number | null | undefined, unit?: string | null): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "";
  const text = value.toLocaleString(viewerMarket().locale, {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  });
  return unit ? `${text} ${unit}` : text;
}

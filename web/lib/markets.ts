/**
 * How each market writes money. A mirror of `app/countries.py`.
 *
 * Two copies in two languages is a real cost, paid deliberately: the browser
 * formats amounts that never pass through a template, so it needs the rules
 * locally. What makes it safe is that it is *guarded* rather than merely
 * documented — `tests/test_countries.py` parses this file and fails if it
 * disagrees with the Python table, so the two cannot drift apart quietly.
 *
 * The grouping is the part worth paying attention to. Lakh and crore are not
 * a property of the rupee; they are the South Asian numbering system. Swapping
 * the symbol and printing "SR 1.2 crore" to a reader in Riyadh is worse than
 * printing rupees, because it looks deliberate.
 */

export type Grouping = "south_asian" | "western";

export type Market = {
  currency: string;
  symbol: string;
  grouping: Grouping;
};

export const MARKETS: Record<string, Market> = {
  PKR: { currency: "PKR", symbol: "Rs", grouping: "south_asian" },
  SAR: { currency: "SAR", symbol: "SR", grouping: "western" },
  AED: { currency: "AED", symbol: "AED", grouping: "western" },
  QAR: { currency: "QAR", symbol: "QR", grouping: "western" },
  OMR: { currency: "OMR", symbol: "OMR", grouping: "western" },
  KWD: { currency: "KWD", symbol: "KD", grouping: "western" },
  BHD: { currency: "BHD", symbol: "BD", grouping: "western" },
};

export const DEFAULT_CURRENCY = "PKR";

/**
 * The market an amount should be written in.
 *
 * Falls back rather than throwing. This is on every path that renders money,
 * and a profile carrying a currency we do not have — a hand-edited row, a
 * market withdrawn — should degrade to rupees, not blank the page.
 */
export function marketFor(currency: string | null | undefined): Market {
  if (!currency) return MARKETS[DEFAULT_CURRENCY];
  return MARKETS[currency.trim().toUpperCase()] ?? MARKETS[DEFAULT_CURRENCY];
}

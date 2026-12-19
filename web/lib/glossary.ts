/**
 * Plain-language explanations of the terms the news uses.
 *
 * Definitions only: what a term means and who does it. No rates, dates or
 * amounts, which change and would go stale here; those come from the
 * sources on each page. Acronyms match case-sensitively on word boundaries
 * ("MPC", not "mpc" inside another word); phrases match in any case.
 */
export interface GlossaryEntry {
  term: string;
  /** Other ways the same term is written. */
  also?: string[];
  meaning: string;
}

export const GLOSSARY: GlossaryEntry[] = [
  {
    term: "SRO",
    also: ["S.R.O.", "Statutory Regulatory Order"],
    meaning:
      "Statutory Regulatory Order: a notification a Pakistani government body, often the FBR or a ministry, issues under powers in an existing law. It can change tax rates, exemptions or procedures without a new act of parliament.",
  },
  {
    term: "MPC",
    also: ["Monetary Policy Committee"],
    meaning:
      "Monetary Policy Committee: the central bank committee that decides the policy rate. In Pakistan it is the State Bank of Pakistan's; in the UK, the Bank of England's.",
  },
  {
    term: "policy rate",
    also: ["interest rate decision", "Bank Rate"],
    meaning:
      "The interest rate a central bank sets to steer borrowing costs across the economy. Banks' lending rates, and so the cost of business loans, usually move with it.",
  },
  {
    term: "OGRA",
    also: ["OGRA review", "Oil and Gas Regulatory Authority"],
    meaning:
      "Oil and Gas Regulatory Authority: Pakistan's regulator for oil and gas. It works out fuel and gas prices under the government's formulas; an OGRA review is one of those workings, which the government then announces or adjusts.",
  },
  {
    term: "NEPRA",
    meaning:
      "National Electric Power Regulatory Authority: the body that sets electricity tariffs in Pakistan and approves monthly and quarterly adjustments to them.",
  },
  {
    term: "FCA",
    also: ["fuel charges adjustment", "fuel cost adjustment"],
    meaning:
      "Fuel charges adjustment: a change to electricity bills for the gap between what fuel for power generation actually cost in a month and the cost assumed in the tariff. It can raise or lower a bill.",
  },
  {
    term: "KIBOR",
    meaning:
      "Karachi Interbank Offered Rate: the benchmark rate at which Pakistani banks lend to each other. Many business loans are priced as KIBOR plus a margin, so they move when it does.",
  },
  {
    term: "FBR",
    also: ["Federal Board of Revenue"],
    meaning: "Federal Board of Revenue: Pakistan's federal tax authority, which collects income tax, sales tax and customs duty.",
  },
  {
    term: "SBP",
    also: ["State Bank of Pakistan"],
    meaning: "State Bank of Pakistan: the country's central bank. It sets the policy rate and regulates banks and foreign exchange.",
  },
  {
    term: "CPI",
    also: ["consumer price index"],
    meaning:
      "Consumer Price Index: the price of a fixed basket of goods and services households buy. Its change over a year is the headline inflation rate.",
  },
  {
    term: "SPI",
    also: ["Sensitive Price Indicator"],
    meaning:
      "Sensitive Price Indicator: the Pakistan Bureau of Statistics' weekly measure of prices of essential items such as flour, sugar, fuel and vegetables.",
  },
  {
    term: "HSD",
    also: ["high-speed diesel", "high speed diesel"],
    meaning: "High-speed diesel: the diesel grade most trucks, buses and generators in Pakistan run on.",
  },
  {
    term: "RLNG",
    also: ["regasified LNG"],
    meaning: "Regasified liquefied natural gas: imported gas, shipped as a liquid and turned back into gas, used by industry and power plants.",
  },
  {
    term: "withholding tax",
    meaning:
      "Tax the payer deducts at source and pays to the tax authority on the payee's behalf, such as tax taken from a supplier's invoice before it is paid.",
  },
  {
    term: "PSX",
    also: ["Pakistan Stock Exchange"],
    meaning: "Pakistan Stock Exchange, where listed companies' shares trade and where they must post material announcements.",
  },
  {
    term: "statutory instrument",
    also: ["S.I."],
    meaning:
      "UK secondary legislation: rules a minister makes under powers given by an Act of Parliament, such as regulations and orders.",
  },
];

const isAcronym = (word: string) => /^[A-Z.]+$/.test(word.replace(/[^A-Za-z.]/g, ""));

function escape(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** Every way each entry is written, longest first so "OGRA review" wins over "OGRA". */
const FORMS: Array<{ form: string; entry: GlossaryEntry }> = GLOSSARY.flatMap((entry) =>
  [entry.term, ...(entry.also ?? [])].map((form) => ({ form, entry }))
).sort((a, b) => b.form.length - a.form.length);

// One case-insensitive pattern; an acronym is then kept only when its case
// matches exactly, so "mpc" in a URL or "sro" in a word is not a term.
const PATTERN = new RegExp(
  FORMS.map(({ form }) => `(?<![A-Za-z0-9])${escape(form)}(?![A-Za-z0-9])`).join("|"),
  "gi"
);

export type Piece = string | { text: string; entry: GlossaryEntry };

/**
 * Text split into plain runs and glossary terms. Only the first mention of
 * each entry is marked: a paragraph with "SRO" underlined five times is
 * harder to read, not easier.
 */
export function annotate(text: string): Piece[] {
  if (!text) return [];
  const pieces: Piece[] = [];
  const seen = new Set<GlossaryEntry>();
  let last = 0;
  for (const match of text.matchAll(PATTERN)) {
    const found = match[0];
    const lower = found.toLowerCase();
    const hit = FORMS.find(({ form }) => (isAcronym(form) ? form === found : form.toLowerCase() === lower));
    if (!hit || seen.has(hit.entry)) continue;
    seen.add(hit.entry);
    const at = match.index ?? 0;
    if (at > last) pieces.push(text.slice(last, at));
    pieces.push({ text: found, entry: hit.entry });
    last = at + found.length;
  }
  if (last < text.length) pieces.push(text.slice(last));
  return pieces;
}

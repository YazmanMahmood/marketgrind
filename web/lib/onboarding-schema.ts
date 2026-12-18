import { z } from "zod";

/**
 * What onboarding collects, and what counts as valid.
 *
 * Zod here is the *client* half. The backend validates independently — the
 * brief requires it for the account fields and it would be required anyway,
 * because a schema in the browser is a courtesy to the person typing, not a
 * control. Nothing here is trusted server-side.
 *
 * Almost everything is optional, deliberately. The brief asks for progressive
 * onboarding with skippable fields, and the product's own position is that a
 * form which refuses to save until it is perfect is a form people abandon
 * halfway. The one genuinely required field is the industry, because it is
 * what decides whether anything reaches the reader at all.
 */

/**
 * Must match `INDUSTRIES` in app/business/industries.py, slug for slug and
 * label for label. The Python table is the authority — it carries the
 * commodities, topics, article labels and operations questions that make an
 * industry mean anything — and this list only has to offer the same options
 * in the same words. A test fails if the two drift apart.
 */
export const INDUSTRIES = [
  { value: "construction", label: "Construction and building materials" },
  { value: "real_estate", label: "Property and real estate" },
  { value: "automotive", label: "Vehicle buying and selling" },
  { value: "furniture", label: "Furniture and home furnishing" },
  { value: "logistics", label: "Logistics and transportation" },
  { value: "manufacturing", label: "Manufacturing" },
  { value: "food_agriculture", label: "Food and agriculture" },
  { value: "retail", label: "Retail and e-commerce" },
  { value: "textile", label: "Textile and garments" },
  { value: "energy", label: "Energy" },
  { value: "technology", label: "Technology and software" },
  { value: "healthcare", label: "Healthcare" },
  { value: "financial_services", label: "Financial services" },
  { value: "import_export", label: "Import and export" },
  { value: "other", label: "Other" },
] as const;

/**
 * The markets registration can offer. Must match the `launched` countries in
 * app/countries.py — a code only here is a sign-up for a feed we cannot
 * fill, and the API rejects it with a 422 rather than storing it. A test
 * compares the two lists.
 *
 * The UK, Ireland, Australia, the US, Germany, France and the Netherlands
 * are defined in the Python table and deliberately absent here: the schema
 * and the formatters can carry them, but there are no sources behind them
 * yet (Stage 4 of the international work).
 */
/**
 * Must match `launched_countries()` in app/countries.py, code for code and
 * in order; tests/test_countries.py parses this block and fails when the
 * two drift. Cities and areas are not copied here: they come from
 * `GET /api/v1/geo`.
 */
export const COUNTRIES = [
  { value: "PK", label: "Pakistan" },
  { value: "SA", label: "Saudi Arabia" },
  { value: "AE", label: "United Arab Emirates" },
  { value: "QA", label: "Qatar" },
  { value: "OM", label: "Oman" },
  { value: "KW", label: "Kuwait" },
  { value: "BH", label: "Bahrain" },
] as const;

export const MONITORING_PRIORITIES = [
  { value: "competitor", label: "Competitor activity" },
  { value: "commodity_prices", label: "Raw material prices" },
  { value: "fuel", label: "Fuel prices" },
  { value: "exchange_rate", label: "Currency exchange rates" },
  { value: "tax_fbr", label: "Government policy and taxes" },
  { value: "tenders", label: "New projects and tenders" },
  { value: "supply_disruption", label: "Supply chain disruptions" },
  { value: "import_duty_customs", label: "Import and export" },
  { value: "regulation_secp", label: "Regulatory changes" },
  { value: "energy_tariffs", label: "Energy and utilities" },
  { value: "interest_rate_sbp", label: "Interest rates and financing" },
] as const;

/**
 * Step 1 — who they are. The backend validates these again.
 *
 * No email. Registration already has it and the step does not render a
 * field for it -- and a required field with nowhere to type it is a form
 * whose Continue button does nothing, with no message, which is what this
 * schema did to every new account for a day.
 */
export const accountSchema = z.object({
  fullName: z.string().trim().min(2, "We need a name to address you by."),
  phone: z.string().optional(),
});

/** Step 2 — what the business is. */
/** An optional choice: a blank select is "not answered", not a wrong answer. */
function unanswered<T extends z.ZodTypeAny>(choice: T) {
  return z.preprocess((value) => (value === "" ? undefined : value), choice.optional());
}

export const identitySchema = z.object({
  companyName: z.string().min(2, "What is the business called?"),
  website: z
    .string()
    .optional()
    .refine(
      (value) => !value || /^https?:\/\/.+\..+/.test(value) || /^[\w-]+\.\w{2,}/.test(value),
      "That does not look like a web address."
    ),
  // A blank <select> submits "", not undefined, and "" fails both an enum
  // and a two-letter length. The step says the industry is the one answer
  // we need, and until this was caught Continue silently refused until all
  // three of these were chosen as well.
  country: unanswered(z.string().length(2)),
  industry: z.string().min(1, "Pick the closest one. You can change it later."),
  subIndustry: z.string().optional(),
  businessType: unanswered(z.enum(["startup", "small_business", "medium_business", "other"])),
  primaryCity: z.string().optional(),
  /** Areas inside the primary city, comma-separated, picked from a list. */
  areas: z.string().optional(),
  operatingRegions: z.string().optional(),
  /** Other markets, as country names from COUNTRIES, comma-separated. Sent
   *  to the API as codes by `marketCodes`. */
  markets: z.string().optional(),
  size: unanswered(z.enum(["micro", "small", "medium", "large"])),
});

/** The names a reader picked, as the codes the API stores. */
export function marketCodes(names: string | undefined | null): string[] {
  if (!names) return [];
  const wanted = new Set(names.split(",").map((n) => n.trim()).filter(Boolean));
  return COUNTRIES.filter((c) => wanted.has(c.label)).map((c) => c.value);
}

/** Step 3 — how it makes money and what it depends on. */
export const modelSchema = z.object({
  description: z.string().optional(),
  products: z.string().optional(),
  targetCustomers: z.string().optional(),
  salesModel: unanswered(z.enum(["b2b", "b2c", "b2g", "mixed"])),
  targetMarkets: z.string().optional(),
  knownCompetitors: z.string().optional(),
  suppliers: z.string().optional(),
  supplyDependencies: z.string().optional(),
  objectives: z.string().optional(),
  commodities: z.string().optional(),
  challenges: z.string().optional(),
});

/** Step 4 — what to watch. */
export const prioritiesSchema = z.object({
  priorities: z.array(z.string()).default([]),
  keywords: z.string().optional(),
});

export type AccountValues = z.infer<typeof accountSchema>;
export type IdentityValues = z.infer<typeof identitySchema>;
export type ModelValues = z.infer<typeof modelSchema>;
export type PrioritiesValues = z.infer<typeof prioritiesSchema>;

export interface OnboardingValues
  extends AccountValues,
    IdentityValues,
    ModelValues,
    PrioritiesValues {}

export const STEPS = [
  { id: "account", title: "About you", schema: accountSchema },
  { id: "identity", title: "Your business", schema: identitySchema },
  { id: "model", title: "How you operate", schema: modelSchema },
  { id: "priorities", title: "What to watch", schema: prioritiesSchema },
  { id: "competitors", title: "Your competitors", schema: null },
] as const;

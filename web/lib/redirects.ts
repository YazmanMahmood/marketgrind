/**
 * Where the old URLs went.
 *
 * Stage 2 of the UI rebuild put every page under one of six sidebar
 * destinations and gave each section tabs. The old addresses are in
 * bookmarks, in emails already sent and in the admin's own habits, so
 * each one redirects -- permanently, with its query string -- to the page
 * that replaced it. `next.config.ts` serves these; `test/redirects.test.ts`
 * holds every destination to a page that exists.
 *
 * No imports: this file is read by next.config.ts at build time.
 */
export const REDIRECTS: ReadonlyArray<{ from: string; to: string }> = [
  { from: "/impact", to: "/costs" },
  { from: "/facts", to: "/costs/prices" },
  { from: "/dependencies", to: "/costs/buying" },
  { from: "/companies", to: "/competitors/companies" },
  { from: "/analysis/competitive", to: "/competitors/analysis" },
  { from: "/markets", to: "/market" },
  { from: "/analysis/market", to: "/market/analysis" },
  { from: "/opportunities", to: "/market/opportunities" },
  { from: "/reports", to: "/market/reports" },
  { from: "/alerts", to: "/settings/alerts" },
  { from: "/newsletters", to: "/settings/alerts" },
  { from: "/monitoring", to: "/settings/alerts" },
  { from: "/sources", to: "/settings/sources" },
];

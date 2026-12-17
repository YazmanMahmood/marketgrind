import { describe, expect, it } from "vitest";

import { NAV } from "@/lib/nav";
import { formatTitle, titleFor } from "@/lib/page-title";

/**
 * The tab's name follows the sidebar's.
 *
 * Every signed-in page is a client component and cannot export metadata,
 * so its title is derived from the navigation at runtime. The rule is only
 * worth having if a nested route resolves to its own entry and not its
 * parent's, and if a route the sidebar does not list still gets a name.
 */
describe("page titles", () => {
  it("names every navigation item by its label", () => {
    for (const item of NAV.flatMap((group) => group.items)) {
      expect(titleFor(item.href)).toBe(item.label);
    }
  });

  it("resolves a nested route to the most specific entry", () => {
    expect(titleFor("/analysis/market")).toBe("Market analysis");
    expect(titleFor("/analysis/competitive")).toBe("Competitive analysis");
    expect(titleFor("/feed/123")).toBe("Feed");
  });

  it("names onboarding, which the sidebar does not list", () => {
    expect(titleFor("/onboarding")).toBe("Set up your business");
  });

  it("falls back to the product name alone", () => {
    expect(titleFor("/nowhere")).toBeNull();
    expect(formatTitle(null)).toBe("MarketGrind");
    expect(formatTitle("Feed")).toBe("Feed · MarketGrind");
  });
});

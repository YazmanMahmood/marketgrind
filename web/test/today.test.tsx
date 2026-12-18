import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import TodayPage, { missingInputs } from "@/app/(app)/overview/page";
import type { CostProfile, Overview } from "@/lib/types";

/**
 * Today's one banner.
 *
 * It names the inputs that are still missing, in words, and goes away
 * when they are all there. A banner that said "complete your profile"
 * sent the reader to a page of seven forms to work out which one; this
 * one says "monthly revenue and cost split" and links to the form.
 */

const mocks = vi.hoisted(() => ({ overview: vi.fn(), settings: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return { ...original, api: { ...original.api, overview: mocks.overview, settings: mocks.settings } };
});
vi.mock("next/navigation", () => ({
  usePathname: () => "/overview",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

const EMPTY_COSTS: CostProfile = {
  pctRawMaterials: 0,
  pctFuelTransport: 0,
  pctEnergy: 0,
  pctLabour: 0,
  pctOther: 0,
  pctImportedMaterials: 0,
  pctUsdExposure: 0,
  monthlyRevenue: null,
  borrowings: null,
  hasForeignDebt: false,
  currency: "PKR",
};

const OVERVIEW: Overview = {
  stats: {
    totalItems: 3,
    urgentCount: 1,
    specificCount: 2,
    pricedCount: 0,
    exposurePctLow: 0,
    exposurePctHigh: 0,
    exposureAmountLow: 0,
    exposureAmountHigh: 0,
    currency: "PKR",
    canPrice: false,
  },
  risks: [],
  opportunities: [],
  recent: [
    {
      id: 1,
      title: "Diesel up Rs 12 a litre",
      summary: null,
      url: "https://example.com/d",
      publishedAt: "2026-12-08T09:00:00Z",
      topic: "fuel",
      category: null,
      urgency: "medium",
      source: { name: "A paper", domain: "example.com", credibility: null },
      why: "you buy diesel",
      matchReason: "dependency",
      matchedValue: "diesel",
      read: false,
      saved: false,
      facts: [],
      impact: null,
      implication: null,
    },
  ],
  indicators: [],
  companies: [],
};

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <TodayPage />
    </QueryClientProvider>
  );
}

afterEach(() => {
  vi.clearAllMocks();
  sessionStorage.clear();
});

describe("missingInputs", () => {
  it("names each of the three inputs that is empty", () => {
    expect(missingInputs(EMPTY_COSTS)).toEqual(["monthly revenue", "cost split", "imported or USD share"]);
    expect(missingInputs({ ...EMPTY_COSTS, monthlyRevenue: 500000 })).toEqual(["cost split", "imported or USD share"]);
    expect(missingInputs({ ...EMPTY_COSTS, monthlyRevenue: 500000, pctRawMaterials: 0.4, pctUsdExposure: 0.1 })).toEqual([]);
  });
});

describe("the profile banner", () => {
  it("says what is still needed and links to the cost form", async () => {
    mocks.overview.mockResolvedValue(OVERVIEW);
    mocks.settings.mockResolvedValue({ costs: { ...EMPTY_COSTS, monthlyRevenue: 500000 } });
    mount();

    const banner = await screen.findByRole("region", { name: "Complete your profile" });
    expect(banner).toHaveTextContent("Add 2 details to see what changes cost you");
    expect(banner).toHaveTextContent("Still needed: cost split and imported or USD share.");
    expect(screen.getByRole("link", { name: /add them in your business profile/i })).toHaveAttribute(
      "href",
      "/settings#costs"
    );
  });

  it("is not shown once the three inputs are there", async () => {
    mocks.overview.mockResolvedValue(OVERVIEW);
    mocks.settings.mockResolvedValue({
      costs: { ...EMPTY_COSTS, monthlyRevenue: 500000, pctRawMaterials: 0.5, pctImportedMaterials: 0.2 },
    });
    mount();

    await screen.findByText("Diesel up Rs 12 a litre");
    expect(screen.queryByRole("region", { name: "Complete your profile" })).toBeNull();
  });

  it("can be put away for the session", async () => {
    mocks.overview.mockResolvedValue(OVERVIEW);
    mocks.settings.mockResolvedValue({ costs: EMPTY_COSTS });
    mount();

    await screen.findByRole("region", { name: "Complete your profile" });
    await userEvent.click(screen.getByRole("button", { name: "Dismiss for now" }));
    expect(screen.queryByRole("region", { name: "Complete your profile" })).toBeNull();
    expect(sessionStorage.getItem("mg-profile-banner")).toBe("1");
  });

  it("shows the cost tile as a sentence, not a dash, while nothing can be priced", async () => {
    mocks.overview.mockResolvedValue(OVERVIEW);
    mocks.settings.mockResolvedValue({ costs: EMPTY_COSTS });
    mount();

    await screen.findByText("Add your costs to see this");
    expect(screen.queryByText("—")).toBeNull();
  });
});

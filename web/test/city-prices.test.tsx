import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CityPricesCard } from "@/components/city-prices";

const mocks = vi.hoisted(() => ({ cityPrices: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return { ...original, api: { ...mocks } };
});

afterEach(() => vi.clearAllMocks());

function mount() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <CityPricesCard />
    </QueryClientProvider>
  );
}

describe("city prices", () => {
  it("lists cities cheapest first with the range, marks the reader's city, and names the source", async () => {
    mocks.cityPrices.mockResolvedValue({
      collectedOn: "2026-12-17",
      items: ["Wheat Flour Bag"],
      item: "Wheat Flour Bag",
      unit: "20 Kg",
      currency: "PKR",
      rows: [
        { city: "Lahore", low: 2550, average: 2830.03, high: 3533 },
        { city: "Islamabad", low: 3800, average: 3809.97, high: 3840 },
      ],
      yourCity: "Lahore",
      sourceName: "Pakistan Bureau of Statistics, Sensitive Price Indicator",
      releaseUrl: "https://www.pbs.gov.pk/release",
      fileUrl: "https://www.pbs.gov.pk/annex.xlsx",
      note: null,
    });
    mount();
    const list = await screen.findByRole("list", { name: "Wheat Flour Bag by city, cheapest first" });
    const cities = Array.from(list.querySelectorAll("li")).map((li) => li.textContent ?? "");
    expect(cities[0]).toMatch(/^Lahore \(your city\)/);
    expect(cities[1]).toMatch(/^Islamabad/);
    expect(screen.getByRole("link", { name: "spreadsheet" })).toHaveAttribute("href", "https://www.pbs.gov.pk/annex.xlsx");
    expect(screen.getByText(/Per 20 kg/)).toBeInTheDocument();
    // Published prices are shown exactly, never rounded like an estimate.
    expect(screen.getByText(/2,550\.00 to .*3,533\.00/)).toBeInTheDocument();
  });

  it("says why when the reader's markets have no such source", async () => {
    mocks.cityPrices.mockResolvedValue({
      collectedOn: null, items: [], item: null, unit: null, currency: "PKR", rows: [], yourCity: null,
      sourceName: "x", releaseUrl: null, fileUrl: null, note: "No source of this kind is verified for your markets yet.",
    });
    mount();
    expect(await screen.findByText("No source of this kind is verified for your markets yet.")).toBeInTheDocument();
  });
});

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { PriceWatchPanel } from "@/components/price-watch";

/** Price watch: set a threshold on the price being looked at, see it fire. */

const mocks = vi.hoisted(() => ({
  priceWatches: vi.fn(),
  addPriceWatch: vi.fn(),
  deletePriceWatch: vi.fn(),
  rearmPriceWatch: vi.fn(),
}));
vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return { ...original, api: { ...mocks } };
});

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <PriceWatchPanel commodity="diesel" unit="PKR_per_litre" latest={281.9} />
    </QueryClientProvider>
  );
}

afterEach(() => vi.clearAllMocks());

describe("price watch", () => {
  it("starts from the latest printed figure and sends the reader's unit", async () => {
    mocks.priceWatches.mockResolvedValue([]);
    mocks.addPriceWatch.mockResolvedValue({});
    const user = userEvent.setup();
    mount();
    const box = screen.getByLabelText("Price (PKR per litre)");
    expect(box).toHaveValue("281.9");
    await user.clear(box);
    await user.type(box, "300");
    await user.click(screen.getByRole("button", { name: "Watch" }));
    await waitFor(() =>
      expect(mocks.addPriceWatch).toHaveBeenCalledWith({
        commodity: "diesel",
        direction: "above",
        threshold: 300,
        unit: "PKR_per_litre",
      })
    );
  });

  it("shows a fired watch with the printed figure and offers to watch again", async () => {
    mocks.priceWatches.mockResolvedValue([
      {
        id: 4, commodity: "diesel", unit: "PKR_per_litre", direction: "above", threshold: 300,
        active: false, createdAt: "2026-12-01T00:00:00Z", triggeredAt: "2026-12-16T09:00:00Z",
        triggeredValue: 305.5, triggeredArticleId: 21,
      },
    ]);
    mount();
    expect(await screen.findByText(/Fired: above 300/)).toBeInTheDocument();
    expect(screen.getByText(/printed at 305.5/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "the article" })).toHaveAttribute("href", "/feed/21");
    expect(screen.getByRole("button", { name: "Watch again" })).toBeInTheDocument();
  });
});

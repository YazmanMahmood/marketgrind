import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import EventPage from "@/app/(app)/feed/[id]/page";
import type { MarketEvent } from "@/lib/types";

/**
 * One development in full.
 *
 * Two things here are decided in the browser and were wrong once. The
 * prompt to fill in the profile linked to a route that did not exist. And
 * saving an event refreshed only this page: the feed and the overview both
 * repeat whether an event is saved, both are cached for a minute, and so
 * "Back to the feed" landed on a card still offering to save what had just
 * been saved.
 */

const mocks = vi.hoisted(() => ({
  event: vi.fn(),
  toggleSave: vi.fn(),
}));

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...original,
    api: { event: mocks.event, toggleSave: mocks.toggleSave },
  };
});
vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "7" }),
  usePathname: () => "/feed/7",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

const EVENT: MarketEvent = {
  id: 7,
  title: "Diesel up Rs 12 a litre",
  summary: null,
  url: "https://example.com/diesel",
  publishedAt: "2026-12-08T09:00:00Z",
  topic: "fuel",
  category: null,
  urgency: "high",
  source: { name: "A paper", domain: "example.com", credibility: null },
  why: "you buy diesel",
  matchReason: "dependency",
  matchedValue: "diesel",
  read: true,
  saved: false,
  facts: [],
  implication: null,
  impact: {
    estimated: false,
    unestimableReason: "Fill in your fuel share in settings and we can price this.",
    pctLow: null,
    pctHigh: null,
    amountLow: null,
    amountHigh: null,
    currency: "PKR",
    confidence: null,
    timeHorizon: null,
    effectChannel: null,
    explanation: null,
    assumptions: [],
    actions: [],
    formulaVersion: null,
  },
};

function mount() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <EventPage />
    </QueryClientProvider>
  );
  return client;
}

afterEach(() => {
  vi.clearAllMocks();
});

describe("the event page", () => {
  it("sends a reader whose estimate needs the profile to the settings page", async () => {
    mocks.event.mockResolvedValue(EVENT);
    mount();

    const link = await screen.findByRole("link", { name: /fill that in now/i });
    // /profile was the old name. There is no page there now.
    expect(link).toHaveAttribute("href", "/settings#costs");
  });

  it("marks the feed and the overview stale when an event is saved", async () => {
    const user = userEvent.setup();
    mocks.event.mockResolvedValue(EVENT);
    mocks.toggleSave.mockResolvedValue({ ok: true, message: "Saved." });
    const client = mount();
    const invalidate = vi.spyOn(client, "invalidateQueries");

    await user.click(await screen.findByRole("button", { name: "Save" }));
    await waitFor(() => expect(mocks.toggleSave).toHaveBeenCalledWith(7));

    // Both repeat the saved flag, both are cached for a minute, neither
    // refetches on focus. Without this the feed still offers to save it.
    await waitFor(() => {
      const keys = invalidate.mock.calls.map(([filters]) => filters?.queryKey);
      expect(keys).toContainEqual(["event", 7]);
      expect(keys).toContainEqual(["feed"]);
      expect(keys).toContainEqual(["overview"]);
    });
  });
});

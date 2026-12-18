import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { WhatIfCard } from "@/components/what-if";

/** What if: a change the reader chooses, priced and labelled as an estimate. */

const mocks = vi.hoisted(() => ({ whatIf: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return { ...original, api: { whatIf: mocks.whatIf } };
});

const CHOICES = {
  scenarios: [{ key: "diesel", label: "Diesel price", unit: "percent" }],
  commodities: ["cement"],
  impact: null,
};

afterEach(() => vi.clearAllMocks());

describe("what if", () => {
  it("asks for the chosen change and shows a range labelled as an estimate", async () => {
    mocks.whatIf.mockImplementation(async (ask?: unknown) =>
      ask
        ? {
            ...CHOICES,
            impact: {
              estimated: true, unestimableReason: null, pctLow: 0.018, pctHigh: 0.028,
              amountLow: 31000, amountHigh: 48000, currency: "PKR", confidence: "low",
              timeHorizon: "immediate", effectChannel: "cost",
              explanation: "Diesel rose 10%.", assumptions: ["Fuel passthrough 45-70%."], actions: [],
            },
          }
        : CHOICES
    );
    const user = userEvent.setup();
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <WhatIfCard />
      </QueryClientProvider>
    );
    await screen.findByRole("option", { name: "Diesel price" });
    await user.click(screen.getByRole("button", { name: "Work it out" }));
    await waitFor(() => expect(mocks.whatIf).toHaveBeenCalledWith({ scenario: "diesel", change: 10, commodity: undefined }));
    expect(await screen.findByText("Estimate of a change you chose")).toBeInTheDocument();
    expect(screen.getByText("Diesel rose 10%.")).toBeInTheDocument();
    expect(screen.getByText(/not financial advice/)).toBeInTheDocument();
  });
});

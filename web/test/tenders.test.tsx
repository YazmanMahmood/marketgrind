import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { OpenTenders } from "@/components/open-tenders";

/** Open tenders: the buyer's closing date, what matched, and Remind me. */

const mocks = vi.hoisted(() => ({ tenders: vi.fn(), tenderRemind: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return { ...original, api: { ...mocks } };
});

afterEach(() => vi.clearAllMocks());

describe("open tenders", () => {
  it("shows closing, what matched, and turns reminders on", async () => {
    mocks.tenders.mockResolvedValue({
      items: [
        {
          id: 5, country: "GB", source: "Find a Tender", title: "Haulage framework", buyer: "A Council",
          category: "Road transport services", url: "https://www.find-tender.service.gov.uk/Notice/1",
          closesAt: "2027-01-20T12:00:00Z", daysLeft: 6, matchedTerm: "haulage", watching: false,
          valueAmount: null, valueCurrency: null,
        },
      ],
      coverage: [{ country: "PK", source: null, note: "No official tender register for Pakistan has been verified for use yet." }],
      terms: ["haulage"],
    });
    mocks.tenderRemind.mockResolvedValue({ ok: true, message: "We will remind you 7 and 2 days before it closes." });
    const user = userEvent.setup();
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <OpenTenders />
      </QueryClientProvider>
    );
    expect(await screen.findByText("Closes in 6 days")).toBeInTheDocument();
    expect(screen.getByText(/matched on “haulage”/)).toBeInTheDocument();
    expect(screen.getByText(/verified for use yet/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Remind me" }));
    await waitFor(() => expect(mocks.tenderRemind).toHaveBeenCalled());
    expect(mocks.tenderRemind.mock.calls[0][0]).toBe(5);
    expect(screen.getByRole("button", { name: "Reminders on" })).toHaveAttribute("aria-pressed", "true");
  });
});

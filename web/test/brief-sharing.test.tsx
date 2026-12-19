import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import WeeklyBriefPage from "@/app/(app)/market/brief/page";
import type { WeeklyBrief } from "@/lib/types";

/** Stop sharing: offered while a link may be live, and withdraws every link. */

const mocks = vi.hoisted(() => ({ weeklyBrief: vi.fn(), shareWeeklyBrief: vi.fn(), stopSharingWeeklyBrief: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return { ...original, api: { ...mocks } };
});

const BRIEF: WeeklyBrief = {
  business: "Ravi Logistics",
  weekEnding: "2026-12-21",
  currency: "PKR",
  items: [],
  exposureLow: 0,
  exposureHigh: 0,
  priced: 0,
  canPrice: false,
  totalItems: 0,
  urgentCount: 0,
  upcoming: [],
  sharedUntil: null,
};

function mount() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
      <WeeklyBriefPage />
    </QueryClientProvider>
  );
}

afterEach(() => vi.clearAllMocks());

describe("stopping a shared brief", () => {
  it("is not offered when no link can be live", async () => {
    mocks.weeklyBrief.mockResolvedValue({ ...BRIEF, linkLiveUntil: null });
    mount();
    expect(await screen.findByRole("button", { name: "Share a link" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Stop sharing" })).not.toBeInTheDocument();
  });

  it("is offered after a reload while a link may be live, and withdraws them", async () => {
    mocks.weeklyBrief.mockResolvedValueOnce({ ...BRIEF, linkLiveUntil: "2026-12-26T09:00:00Z" });
    mocks.weeklyBrief.mockResolvedValue({ ...BRIEF, linkLiveUntil: null });
    mocks.stopSharingWeeklyBrief.mockResolvedValue({ ok: true, message: "Every link to this brief has stopped working." });
    const user = userEvent.setup();
    mount();
    expect(await screen.findByText(/may still be open until/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Stop sharing" }));
    await waitFor(() => expect(mocks.stopSharingWeeklyBrief).toHaveBeenCalled());
    await waitFor(() => expect(screen.queryByRole("button", { name: "Stop sharing" })).not.toBeInTheDocument());
  });
});

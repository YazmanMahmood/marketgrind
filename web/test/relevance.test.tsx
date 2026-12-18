import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { RelevanceCard } from "@/components/relevance-card";
import { RelevanceControls, muteTargets } from "@/components/relevance-controls";
import type { MarketEvent } from "@/lib/types";

/** Useful / Not relevant, the mute offer, and the Settings list with undo. */

const mocks = vi.hoisted(() => ({ setFeedback: vi.fn(), mute: vi.fn(), undoMute: vi.fn(), relevance: vi.fn(), resetRule: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return { ...original, api: { ...mocks } };
});

const event = {
  id: 9,
  title: "Diesel up",
  url: "https://example.com",
  topic: "fuel",
  source: { id: 4, name: "Dawn" },
  matchReason: "company",
  matchedValue: "Lucky Cement",
  feedback: null,
} as unknown as MarketEvent;

function mount(node: React.ReactNode) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>
  );
}

afterEach(() => vi.clearAllMocks());

describe("relevance", () => {
  it("offers to mute the topic, source and matched company", () => {
    expect(muteTargets(event).map((t) => `${t.kind}:${t.value}`)).toEqual(["topic:fuel", "source:4", "company:Lucky Cement"]);
  });

  it("records Not relevant and then offers the mutes", async () => {
    mocks.setFeedback.mockResolvedValue({ verdict: "not_relevant" });
    const user = userEvent.setup();
    mount(<RelevanceControls event={event} />);
    expect(screen.queryByText("Stop showing items about")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Not relevant" }));
    expect(screen.getByRole("button", { name: "Not relevant" })).toHaveAttribute("aria-pressed", "true");
    await waitFor(() => expect(mocks.setFeedback).toHaveBeenCalledWith(9, "not_relevant"));
    expect(screen.getByRole("button", { name: "Dawn" })).toBeInTheDocument();
  });

  it("lists every mute in Settings with an undo", async () => {
    mocks.relevance.mockResolvedValue({
      mutes: [{ id: 1, kind: "source", label: "Dawn", createdAt: "2026-12-19T00:00:00Z" }],
      rules: [{ reason: "city", label: "A city you are in", useful: 0, notRelevant: 6, weight: 0.125, turnedDown: true }],
      minVotes: 5,
      turnDownBelow: 0.25,
    });
    mocks.undoMute.mockResolvedValue({ mutes: [], rules: [], minVotes: 5, turnDownBelow: 0.25 });
    const user = userEvent.setup();
    mount(<RelevanceCard />);
    expect(await screen.findByText("Dawn")).toBeInTheDocument();
    expect(screen.getByText("Turned down")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(mocks.undoMute).toHaveBeenCalled());
    expect(mocks.undoMute.mock.calls[0][0]).toBe(1);
  });
});

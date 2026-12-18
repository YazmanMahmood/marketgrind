import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Freshness, WhyThisSource } from "@/components/freshness";

const mocks = vi.hoisted(() => ({ freshness: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return { ...original, api: { ...mocks } };
});

afterEach(() => vi.clearAllMocks());

function mount(node: React.ReactNode) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
}

describe("freshness", () => {
  it("says when the data last changed, and nothing when unknown", async () => {
    mocks.freshness.mockResolvedValue({
      sourcesCheckedAt: null,
      feedUpdatedAt: new Date(Date.now() - 2 * 3600_000).toISOString(),
      pricesUpdatedAt: null,
    });
    mount(
      <>
        <Freshness kind="feedUpdatedAt" />
        <Freshness kind="pricesUpdatedAt" />
      </>
    );
    expect(await screen.findByText(/^Updated /)).toBeInTheDocument();
    expect(screen.getAllByText(/^Updated /)).toHaveLength(1);
  });

  it("explains the source on request", async () => {
    const user = userEvent.setup();
    mount(
      <WhyThisSource
        source={{ id: 1, name: "Dawn", domain: "dawn.com", credibility: 85, tier: "2", tierLabel: "Major business newspaper", country: "PK", lastSuccessAt: null } as never}
      />
    );
    expect(screen.queryByText("Major business newspaper (tier 2)")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Why this source" }));
    expect(screen.getByText("Major business newspaper (tier 2)")).toBeInTheDocument();
    expect(screen.getByText("Pakistan")).toBeInTheDocument();
    expect(screen.getByText("85 of 100")).toBeInTheDocument();
    expect(screen.getByText("Not recorded")).toBeInTheDocument();
  });
});

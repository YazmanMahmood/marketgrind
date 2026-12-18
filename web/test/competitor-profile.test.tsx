import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import CompetitorProfilePage from "@/app/(app)/competitors/[id]/page";

/** One company's page: the record, the timeline with quotes, the feed items. */

const mocks = vi.hoisted(() => ({
  competitor: vi.fn(),
  competitorDevelopments: vi.fn(),
  feed: vi.fn(),
  competitorSocial: vi.fn(),
}));
vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return { ...original, api: { ...mocks } };
});
vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "3" }),
  usePathname: () => "/competitors/3",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

afterEach(() => vi.clearAllMocks());

describe("a competitor's page", () => {
  it("shows the timeline with each development's quoted source and the feed items naming them", async () => {
    mocks.competitor.mockResolvedValue({
      id: 3, name: "Lucky Cement", relationship: "competitor", status: "confirmed", sector: "cement",
      website: null, headOffice: null, notes: null, suggestionNote: null, competitorType: "direct",
      scale: "peer", evidenceLevel: "observed", evidenceArticleId: 12, evidenceUrl: null,
      evidenceSnippet: "Lucky Cement won the ring road supply", confidence: 0.8, location: "Karachi",
      mentions: 4, developmentCount: 1, latest: null, verificationStatus: "unchecked",
      lastVerifiedAt: null, lastMentionedAt: "2026-12-10T00:00:00Z", flags: [],
    });
    mocks.competitorDevelopments.mockResolvedValue([
      {
        id: 1, kind: "expansion", verification: "reported", headline: "New line at Pezu",
        evidence: "The company commissioned a new line at Pezu.", location: null, occurredOn: "2026-12-01",
        amount: null, amountUnit: null, articleId: 44, articleTitle: null, sourceName: "Dawn",
      },
    ]);
    mocks.feed.mockResolvedValue({ items: [], total: 0, offset: 0, limit: 10 });
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <CompetitorProfilePage />
      </QueryClientProvider>
    );
    expect(await screen.findByRole("heading", { name: "Lucky Cement" })).toBeInTheDocument();
    expect(await screen.findByText("New line at Pezu")).toBeInTheDocument();
    expect(screen.getByText(/commissioned a new line at Pezu/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Lucky Cement won the ring road supply" })).toHaveAttribute("href", "/feed/12");
    expect(await screen.findByText("Nothing in your feed names them yet.")).toBeInTheDocument();
    expect(mocks.feed).toHaveBeenCalledWith({ q: "Lucky Cement", limit: 10 });
  });
});

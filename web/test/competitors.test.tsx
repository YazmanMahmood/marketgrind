import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import CompetitorsPage from "@/app/(app)/competitors/page";
import type { Competitor, Competitors } from "@/lib/types";

/**
 * The competitors page.
 *
 * Confirming a suggestion changes who is watched, and four other pages
 * repeat that: the overview's competitor tiles, the feed (the matcher's
 * first rule is "a company you track"), the companies list and the
 * competitive analysis. All of them are cached for a minute with no refetch
 * on focus, so a decision that refreshed only this page left a reader who
 * confirmed a competitor and opened the overview to see it finding nothing.
 */

const mocks = vi.hoisted(() => ({
  setCompetitorWebsite: vi.fn(),
  competitors: vi.fn(),
  decideCompetitor: vi.fn(),
  undoDismissCompetitor: vi.fn(),
  suggestCompetitors: vi.fn(),
  competitorSocial: vi.fn(),
}));

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return { ...original, api: { ...mocks } };
});
vi.mock("next/navigation", () => ({
  usePathname: () => "/competitors",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));
// echarts wants a canvas; jsdom has none.
vi.mock("@/components/charts", () => ({ ActivityStripChart: () => null }));

const SUGGESTED: Competitor = {
  id: 3,
  name: "Lucky Cement",
  relationship: "competitor",
  status: "suggested",
  sector: "cement",
  website: null,
  headOffice: null,
  notes: null,
  suggestionNote: "Named in two articles about Punjab contracts.",
  competitorType: "direct",
  scale: "peer",
  evidenceLevel: "observed",
  evidenceArticleId: 12,
  evidenceUrl: null,
  evidenceSnippet: "Lucky Cement won the Lahore ring road supply",
  confidence: 0.7,
  location: "Karachi",
  mentions: 2,
  developmentCount: 0,
  latest: null,
  verificationStatus: "unchecked",
  lastVerifiedAt: null,
  lastMentionedAt: null,
  flags: [],
};

const DATA: Competitors = {
  confirmed: [],
  suggested: [SUGGESTED],
  developments: [],
  discoveryAvailable: false,
  windowDays: 90,
  windowChoices: [30, 90, 180],
  sort: "newest",
  developmentsLimitation: "Nothing is watched yet.",
};

function mount() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <CompetitorsPage />
    </QueryClientProvider>
  );
  return client;
}

afterEach(() => {
  vi.clearAllMocks();
});

describe("deciding on a suggestion", () => {
  it("marks every page that repeats the watchlist stale", async () => {
    const user = userEvent.setup();
    mocks.competitors.mockResolvedValue(DATA);
    mocks.decideCompetitor.mockResolvedValue({ ok: true, message: "Watching." });
    const client = mount();
    const invalidate = vi.spyOn(client, "invalidateQueries");

    await user.click(await screen.findByRole("button", { name: "Watch" }));
    await waitFor(() => expect(mocks.decideCompetitor).toHaveBeenCalledWith(3, true));

    await waitFor(() => {
      const keys = invalidate.mock.calls.map(([filters]) => filters?.queryKey);
      expect(keys).toContainEqual(["competitors"]);
      expect(keys).toContainEqual(["overview"]);
      expect(keys).toContainEqual(["feed"]);
      expect(keys).toContainEqual(["companies"]);
      // The analysis page keys by ["competitive-analysis", days]; the
      // prefix matches every window.
      expect(keys).toContainEqual(["competitive-analysis"]);
    });
  });
});


describe("what stands behind a suggestion", () => {
  it("shows a verified one with the page that proved it", async () => {
    mocks.competitors.mockResolvedValue({
      ...DATA,
      suggested: [
        {
          ...SUGGESTED,
          id: 43,
          name: "Kohinoor Mills",
          evidenceLevel: "verified",
          evidenceArticleId: null,
          evidenceUrl: "https://www.kohinoormills.com/",
          evidenceSnippet: "Kohinoor Mills Limited",
        },
      ],
    });
    mount();

    // The badge. The legend that explains the badges is a tooltip now.
    expect(await screen.findAllByText("Verified on their website")).toHaveLength(1);
    const proof = screen.getByRole("link", { name: "Kohinoor Mills Limited" });
    expect(proof).toHaveAttribute("href", "https://www.kohinoormills.com/");
    expect(proof).toHaveAttribute("rel", expect.stringContaining("noopener"));
  });

  it("says plainly when a name is the model's own", async () => {
    mocks.competitors.mockResolvedValue({
      ...DATA,
      suggested: [
        { ...SUGGESTED, id: 44, name: "Nishat Mills", evidenceLevel: "unverified", evidenceArticleId: null },
      ],
    });
    mount();

    expect(await screen.findAllByText("Unverified")).toHaveLength(1);
    expect(
      screen.getByText(/Not verified: suggested from the model.s general knowledge/)
    ).toBeInTheDocument();
  });
});

describe("a company we cannot read yet", () => {
  it("takes a website by hand and marks the watchlist stale", async () => {
    const user = userEvent.setup();
    mocks.competitors.mockResolvedValue({
      ...DATA,
      suggested: [],
      confirmed: [{ ...SUGGESTED, id: 50, name: "Lucky Cement", status: "confirmed", website: null }],
    });
    mocks.setCompetitorWebsite.mockResolvedValue({ ok: true, message: "We will read it from the next collection." });
    const client = mount();
    const invalidate = vi.spyOn(client, "invalidateQueries");

    const box = await screen.findByLabelText("Website for Lucky Cement");
    expect(screen.getByText("No website yet")).toBeInTheDocument();
    await user.type(box, "lucky-cement.com");
    await user.click(screen.getByRole("button", { name: "Add website" }));

    await waitFor(() => expect(mocks.setCompetitorWebsite).toHaveBeenCalledWith(50, "lucky-cement.com"));
    await waitFor(() => {
      const keys = invalidate.mock.calls.map(([filters]) => filters?.queryKey);
      expect(keys).toContainEqual(["competitors"]);
    });
  });

  it("shows the server's reason when the address is refused", async () => {
    const user = userEvent.setup();
    mocks.competitors.mockResolvedValue({
      ...DATA,
      suggested: [],
      confirmed: [{ ...SUGGESTED, id: 50, name: "Lucky Cement", status: "confirmed", website: null }],
    });
    mocks.setCompetitorWebsite.mockRejectedValue(new Error("That does not look like a website address."));
    mount();

    await user.type(await screen.findByLabelText("Website for Lucky Cement"), "not a site");
    await user.click(screen.getByRole("button", { name: "Add website" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("That does not look like a website address.");
  });
});

describe("dismissing a suggestion", () => {
  it("takes it off the list at once and offers to undo", async () => {
    const { ToastProvider } = await import("@/components/ui/toast");
    const user = userEvent.setup();
    mocks.competitors.mockResolvedValue(DATA);
    let finish: (value: unknown) => void = () => undefined;
    mocks.decideCompetitor.mockReturnValue(new Promise((resolve) => (finish = resolve)));
    mocks.undoDismissCompetitor.mockResolvedValue({ ok: true, message: "" });
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
    });
    render(
      <QueryClientProvider client={client}>
        <ToastProvider>
          <CompetitorsPage />
        </ToastProvider>
      </QueryClientProvider>
    );

    await user.click(await screen.findByRole("button", { name: "Not a competitor" }));
    // Gone before the server has answered.
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: "Not a competitor" })).not.toBeInTheDocument()
    );
    finish({ ok: true, message: "" });

    await user.click(await screen.findByRole("button", { name: "Undo" }));
    await waitFor(() => expect(mocks.undoDismissCompetitor).toHaveBeenCalledWith(3));
  });
});

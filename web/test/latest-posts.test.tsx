import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { SocialPanel } from "@/components/social-panel";
import type { CompetitorSocial, LatestPosts } from "@/lib/types";

/**
 * "Check latest posts" on a competitor.
 *
 * A button, not a query: the answer is a live Google search through Gemini
 * that the terms forbid storing, caching or sharing, so nothing runs until
 * the reader asks and nothing is kept after. What is checked here is what
 * the reader is told: which links were in the search results and which are
 * the model's own, that the summary is labelled as an AI summary, that
 * Google's Search Suggestions block is rendered, and that a reached limit
 * reads as "try tomorrow" rather than as an error.
 */

const mocks = vi.hoisted(() => ({
  competitorSocial: vi.fn(),
  checkLatestPosts: vi.fn(),
}));

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return { ...original, api: { ...mocks } };
});
vi.mock("@/components/charts", () => ({ PostReachChart: () => null }));

const SOCIAL: CompetitorSocial = {
  companyId: 1,
  profiles: [],
  posts: [],
  findings: [],
  notices: [],
  noticesLimitation: "",
  findingsLimitation: "",
  limitation: "",
  engagement: null,
} as unknown as CompetitorSocial;

const ANSWER: LatestPosts = {
  companyId: 1,
  checkedAt: "2026-12-18T09:00:00Z",
  posts: [
    {
      platform: "instagram",
      platformLabel: "Instagram",
      url: "https://www.instagram.com/p/C9abcDEF12/",
      account: "luckycement",
      text: "New Pezu line now running.",
      publishedAt: "2026-12-16",
      byCompany: true,
      origin: "search",
      originLabel: "found by Google Search",
    },
    {
      platform: "x",
      platformLabel: "X",
      url: "https://x.com/LuckyCementLtd/status/1865123456789012345",
      account: null,
      text: "",
      publishedAt: null,
      byCompany: false,
      origin: "model",
      originLabel: "model's own, unverified",
    },
  ],
  summary: "Promoting the new Pezu line and a dealer offer.",
  summaryLabel: "AI summary of search results",
  searchSuggestionsHtml: '<div class="container"><a href="https://www.google.com/search?q=lucky+cement">lucky cement</a></div>',
  searchQueries: ["Lucky Cement instagram"],
  limitation: "",
  limited: false,
};

function mount() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <SocialPanel companyId={1} companyName="Lucky Cement" />
    </QueryClientProvider>
  );
}

afterEach(() => {
  vi.clearAllMocks();
});

describe("checking a competitor's latest posts", () => {
  it("asks nothing until the reader presses the button, then labels what came back", async () => {
    mocks.competitorSocial.mockResolvedValue(SOCIAL);
    mocks.checkLatestPosts.mockResolvedValue(ANSWER);
    mount();

    const button = await screen.findByRole("button", { name: "Check latest posts" });
    expect(mocks.checkLatestPosts).not.toHaveBeenCalled();

    await userEvent.setup().click(button);

    expect(await screen.findByText("New Pezu line now running.")).toBeInTheDocument();
    expect(mocks.checkLatestPosts).toHaveBeenCalledWith(1);
    expect(screen.getByText("found by Google Search")).toBeInTheDocument();
    expect(screen.getByText("model's own, unverified")).toBeInTheDocument();
    expect(screen.getByText("about them, not by them")).toBeInTheDocument();
    expect(screen.getByText("AI summary of search results")).toBeInTheDocument();
    expect(screen.getByText("Promoting the new Pezu line and a dealer offer.")).toBeInTheDocument();

    const frame = screen.getByTitle("Google Search Suggestions") as HTMLIFrameElement;
    expect(frame.getAttribute("srcdoc")).toContain('class="container"');
    expect(frame.getAttribute("sandbox")).not.toContain("allow-scripts");
    expect(screen.getByText(/Not stored; check again/)).toBeInTheDocument();
  });

  it("says a reached limit plainly", async () => {
    mocks.competitorSocial.mockResolvedValue(SOCIAL);
    mocks.checkLatestPosts.mockResolvedValue({
      ...ANSWER,
      posts: [],
      summary: "",
      searchSuggestionsHtml: null,
      limitation: "Daily limit reached for checking posts. Try again tomorrow.",
      limited: true,
    });
    mount();

    await userEvent.setup().click(await screen.findByRole("button", { name: "Check latest posts" }));

    expect(
      await screen.findByText("Daily limit reached for checking posts. Try again tomorrow.")
    ).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

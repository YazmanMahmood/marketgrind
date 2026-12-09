import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SocialPanel } from "@/components/social-panel";
import type { CompetitorSocial, SocialEngagement } from "@/lib/types";

/**
 * How a competitor's engagement is shown.
 *
 * The arithmetic is tested in `tests/test_engagement.py`; what is tested
 * here is the half that can undo it. Every one of these figures can be
 * genuinely null, and the browser is where a null quietly becomes a zero —
 * `{views ?? 0}` is a one-character change that turns "the platform told us
 * nothing" into "nobody watched it".
 */

const BASE: CompetitorSocial = {
  companyId: 1,
  profiles: [
    {
      id: 1,
      platform: "youtube",
      platformLabel: "YouTube",
      handle: "@rival",
      url: "https://youtube.invalid/@rival",
      verification: "verified",
      evidenceUrl: "https://rival.invalid/",
      evidenceNote: null,
      verifiedAt: "2026-11-01T00:00:00Z",
      collectionLimitation: "",
      setupRequired: "",
      postCount: 5,
    },
  ],
  posts: [],
  findings: [],
  notices: [],
  noticesLimitation: "",
  engagement: null,
  limitation: "",
  findingsLimitation: "",
};

function engagement(overrides: Partial<SocialEngagement> = {}): SocialEngagement {
  return {
    postsCounted: 5,
    windowDays: 40,
    cadenceDays: 7,
    views: { typical: 200, counted: 5 },
    likes: null,
    comments: null,
    direction: null,
    change: null,
    bestPostId: null,
    bestPostUrl: null,
    bestPostViews: null,
    limitation: "",
    ...overrides,
  };
}

function renderPanel(social: CompetitorSocial) {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      statusText: "OK",
      json: async () => social,
    } as Response)
  );

  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <SocialPanel companyId={1} companyName="A Rival" />
    </QueryClientProvider>
  );
}

beforeEach(() => {
  vi.restoreAllMocks();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("a metric nobody measured", () => {
  it("is left out rather than drawn as zero", async () => {
    // YouTube returns views but not always the rest. Rendering the absent
    // ones as 0 would say this competitor's posts get no likes at all,
    // which is a claim nothing in the data supports.
    renderPanel({ ...BASE, engagement: engagement() });

    expect(await screen.findByText(/typical views/i)).toBeInTheDocument();
    expect(screen.queryByText(/typical likes/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/typical comments/i)).not.toBeInTheDocument();
  });

  it("explains itself when no metric came back at all", async () => {
    renderPanel({
      ...BASE,
      engagement: engagement({
        views: null,
        limitation: "No engagement figures have been collected for these posts.",
      }),
    });

    expect(await screen.findByText(/no engagement figures/i)).toBeInTheDocument();
  });
});

describe("how far a figure can be trusted", () => {
  it("shows the denominator beside the figure, not away from it", async () => {
    // "Typical views: 200" over twenty posts and over three posts are
    // different claims. Separated from its count, the figure reads as the
    // first whichever it is.
    renderPanel({
      ...BASE,
      engagement: engagement({ postsCounted: 20, views: { typical: 200, counted: 3 } }),
    });

    expect(await screen.findByText(/from 3 posts/i)).toBeInTheDocument();
  });

  it("says one post rather than 1 posts", async () => {
    renderPanel({
      ...BASE,
      engagement: engagement({ views: { typical: 200, counted: 1 } }),
    });

    expect(await screen.findByText(/from 1 post$/i)).toBeInTheDocument();
  });
});

describe("the direction", () => {
  it("is not shown at all when there was not enough to call one", async () => {
    // Null is a state to render, never a reason to fall back to "steady".
    // A competitor described as steady on the strength of two uploads is a
    // competitor the reader has been told something false about.
    renderPanel({
      ...BASE,
      engagement: engagement({
        direction: null,
        limitation: "2 post(s) collected. A trend needs at least 4.",
      }),
    });

    await screen.findByText(/typical views/i);
    for (const word of [/rising/i, /falling/i, /steady/i]) {
      expect(screen.queryByText(word)).not.toBeInTheDocument();
    }
    expect(screen.getByText(/a trend needs at least 4/i)).toBeInTheDocument();
  });

  it("carries the size of the move with it", async () => {
    // A direction with no size is not actionable and a size with no
    // direction is not readable, so neither is published alone.
    renderPanel({
      ...BASE,
      engagement: engagement({ direction: "rising", change: 3 }),
    });

    expect(await screen.findByText(/rising/i)).toBeInTheDocument();
    expect(screen.getByText(/300%/)).toBeInTheDocument();
  });

  it("does not put a percentage on steady", async () => {
    // "Steady, 4%" invites the reader to treat 4% as a finding, which is
    // the opposite of what steady means.
    renderPanel({
      ...BASE,
      engagement: engagement({ direction: "steady", change: 0.04 }),
    });

    expect(await screen.findByText(/steady/i)).toBeInTheDocument();
    expect(screen.queryByText(/4%/)).not.toBeInTheDocument();
  });
});

describe("the post that travelled furthest", () => {
  it("is linked so the claim can be checked against the thing itself", async () => {
    renderPanel({
      ...BASE,
      engagement: engagement({
        bestPostId: 7,
        bestPostUrl: "https://youtube.invalid/watch?v=7",
        bestPostViews: 9000,
      }),
    });

    const link = await screen.findByRole("link", { name: /see it/i });
    expect(link).toHaveAttribute("href", "https://youtube.invalid/watch?v=7");
    expect(screen.getByText(/9,000/)).toBeInTheDocument();
  });

  it("is absent when no view counts exist to rank on", async () => {
    renderPanel({ ...BASE, engagement: engagement({ views: null, likes: { typical: 4, counted: 5 } }) });

    await screen.findByText(/typical likes/i);
    expect(screen.queryByRole("link", { name: /see it/i })).not.toBeInTheDocument();
  });
});

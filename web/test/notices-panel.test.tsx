import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { SocialPanel } from "@/components/social-panel";
import type { CompanyNotice, CompetitorSocial } from "@/lib/types";

/**
 * What a competitor's own website says.
 *
 * The backend collected these into a table nothing read, which is the
 * failure these tests exist to stop recurring: a notice that reaches the
 * payload must reach the page, in the company's words, with the page it
 * came from, and saying whether it is still up.
 */

const EMPTY: CompetitorSocial = {
  companyId: 1,
  profiles: [],
  posts: [],
  findings: [],
  notices: [],
  noticesLimitation: "",
  engagement: null,
  limitation: "No social accounts have been verified for this company.",
  findingsLimitation: "",
};

function notice(overrides: Partial<CompanyNotice> = {}): CompanyNotice {
  return {
    id: 1,
    url: "https://rival.invalid/service_alerts",
    text: "Deliveries to Rawalakot and Kotli are suspended until further notice.",
    firstSeenAt: "2026-12-01T06:00:00Z",
    lastSeenAt: "2026-12-08T06:00:00Z",
    goneAt: null,
    stillUp: true,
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

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("a website notice", () => {
  it("is shown in their words, linked to their page, and marked as showing", async () => {
    renderPanel({ ...EMPTY, notices: [notice()] });

    expect(
      await screen.findByText(/Deliveries to Rawalakot and Kotli are suspended/)
    ).toBeInTheDocument();
    expect(screen.getByText("showing now")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /their own page/i })).toHaveAttribute(
      "href",
      "https://rival.invalid/service_alerts"
    );
  });

  it("says when it came down rather than vanishing", async () => {
    renderPanel({
      ...EMPTY,
      notices: [notice({ goneAt: "2026-12-05T06:00:00Z", stillUp: false })],
    });

    expect(await screen.findByText(/taken down 5 Dec 2026/)).toBeInTheDocument();
    expect(screen.queryByText("showing now")).not.toBeInTheDocument();
  });

  it("explains an empty section instead of hiding it", async () => {
    renderPanel({
      ...EMPTY,
      noticesLimitation:
        "We have no website for them, so there is no page to read notices from.",
    });

    expect(await screen.findByText(/no page to read notices from/)).toBeInTheDocument();
    expect(screen.getByText(/on their website/i)).toBeInTheDocument();
  });
});

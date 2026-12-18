import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import SourcesPage from "@/app/(app)/settings/sources/page";
import type { SourceEntry, Sources } from "@/lib/types";

/**
 * The Sources page.
 *
 * What it must get right: switched-off sources are listed but out of the
 * way, each row shows one word for its state beside both counts, and the
 * summary describes the whole product rather than the filtered view.
 */

const mocks = vi.hoisted(() => ({
  sources: vi.fn(),
  replace: vi.fn(),
  searchParams: new URLSearchParams(),
}));

vi.mock("@/lib/api", () => ({ api: { sources: mocks.sources } }));
vi.mock("next/navigation", () => ({
  usePathname: () => "/sources",
  useSearchParams: () => mocks.searchParams,
  useRouter: () => ({ push: vi.fn(), replace: mocks.replace }),
}));

function entry(patch: Partial<SourceEntry>): SourceEntry {
  return {
    id: 1,
    name: "Dawn",
    domain: "dawn.com",
    tier: "1",
    category: "economy",
    language: "english",
    method: "rss",
    state: "reading",
    lastNewItemAt: null,
    published: 0,
    reached: 0,
    latestArticleId: null,
    latestTitle: null,
    latestPublishedAt: null,
    ...patch,
  };
}

const DATA: Sources = {
  items: [
    entry({ id: 1, name: "Business Recorder", domain: "brecorder.com", state: "quiet", published: 30, reached: 4, latestArticleId: 42, latestTitle: "Petrol up Rs2" }),
    entry({ id: 2, name: "Dawn", state: "reading", published: 12, reached: 0 }),
    entry({ id: 3, name: "Old Blog", domain: "oldblog.pk", state: "off" }),
    entry({ id: 4, name: "Older Blog", domain: "olderblog.pk", state: "off" }),
  ],
  summary: { total: 4, collecting: 2, quiet: 1, reachedFrom: 1 },
  windowDays: 90,
  windowChoices: [30, 90, 180, 365],
  silentAfterDays: 3,
};

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <SourcesPage />
    </QueryClientProvider>
  );
}

afterEach(() => {
  vi.clearAllMocks();
  mocks.searchParams = new URLSearchParams();
});

describe("the sources page", () => {
  it("hides switched-off sources by default and says how many there are", async () => {
    mocks.sources.mockResolvedValue(DATA);
    mount();

    expect(await screen.findByText("Business Recorder")).toBeInTheDocument();
    expect(screen.getByText("Dawn")).toBeInTheDocument();
    expect(screen.queryByText("Old Blog")).not.toBeInTheDocument();
    expect(screen.getByText(/2 more sources are listed but switched off/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Show all 4" }));
    expect(mocks.replace).toHaveBeenCalledWith("/sources?show=all", { scroll: false });
  });

  it("shows every source when asked", async () => {
    mocks.searchParams = new URLSearchParams("show=all");
    mocks.sources.mockResolvedValue(DATA);
    mount();

    expect(await screen.findByText("Old Blog")).toBeInTheDocument();
    expect(screen.getByText("Older Blog")).toBeInTheDocument();
  });

  it("gives each source one word and both counts", async () => {
    mocks.sources.mockResolvedValue(DATA);
    mount();

    const row = (await screen.findByText("Business Recorder")).closest("li") as HTMLElement;
    expect(within(row).getByText("Quiet")).toBeInTheDocument();
    expect(within(row).getByText("30")).toBeInTheDocument();
    expect(within(row).getByText("4")).toBeInTheDocument();
    expect(within(row).getByRole("link", { name: "Petrol up Rs2" })).toHaveAttribute(
      "href",
      "/feed/42"
    );
    const quiet = screen.getByText("Dawn").closest("li") as HTMLElement;
    expect(within(quiet).getByText("Reading")).toBeInTheDocument();
    expect(within(quiet).queryByText(/Latest for you/)).not.toBeInTheDocument();
  });

  it("summarises the whole product, not the filtered view", async () => {
    mocks.sources.mockResolvedValue(DATA);
    mount();

    await screen.findByText("Business Recorder");
    expect(screen.getByText("Being read", { selector: "p" })).toBeInTheDocument();
    expect(screen.getByText("of 4 listed")).toBeInTheDocument();
    expect(screen.getByText("nothing new for 3 days or more")).toBeInTheDocument();
  });

  it("puts the search in the URL", async () => {
    mocks.sources.mockResolvedValue(DATA);
    mount();

    await screen.findByText("Dawn");
    await userEvent.type(screen.getByLabelText("Search sources"), "brec{enter}");
    expect(mocks.replace).toHaveBeenCalledWith("/sources?q=brec", { scroll: false });
  });
});

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import FeedPage from "@/app/(app)/feed/page";

/**
 * The feed's filters.
 *
 * They live in the URL, and the search box keeps its own draft so that
 * typing does not fire a request per keystroke. That makes two copies of
 * the query, and "Clear filters" has to clear both: the toolbar's button
 * did, and the one in the empty state did not — so a search that found
 * nothing was cleared from the URL and left sitting in the box above an
 * unfiltered list, looking like the thing that had produced it.
 */

const mocks = vi.hoisted(() => ({
  feed: vi.fn(),
  event: vi.fn(),
  replace: vi.fn(),
  searchParams: new URLSearchParams(),
}));

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return { ...original, api: { feed: mocks.feed, event: mocks.event } };
});
vi.mock("next/navigation", () => ({
  usePathname: () => "/feed",
  useSearchParams: () => mocks.searchParams,
  useRouter: () => ({ push: vi.fn(), replace: mocks.replace }),
}));

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <FeedPage />
    </QueryClientProvider>
  );
}

afterEach(() => {
  vi.clearAllMocks();
  mocks.searchParams = new URLSearchParams();
});


/** An element's text without hidden descriptions (the glossary's). */
function visibleText(element: Element): string {
  const copy = element.cloneNode(true) as Element;
  copy.querySelectorAll("[hidden]").forEach((node) => node.remove());
  return copy.textContent ?? "";
}

describe("clearing the filters from the empty state", () => {
  it("empties the search box as well as the URL", async () => {
    const user = userEvent.setup();
    mocks.searchParams = new URLSearchParams("q=bitumen");
    mocks.feed.mockResolvedValue({ items: [], total: 0, offset: 0, limit: 25 });
    mount();

    await screen.findByText("Nothing matches these filters.");
    const box = screen.getByLabelText("Search");
    expect(box).toHaveValue("bitumen");

    // Two buttons say "Clear filters" once a filter is active: the toolbar's
    // and the empty state's. The second is the one that forgot the box.
    const buttons = screen.getAllByRole("button", { name: "Clear filters" });
    await user.click(buttons[buttons.length - 1]);

    await waitFor(() => expect(mocks.replace).toHaveBeenCalledWith("/feed"));
    expect(box).toHaveValue("");
  });
});

const EVENT = {
  id: 7,
  title: "Diesel up Rs5 a litre",
  summary: null,
  url: "https://example.com/a",
  publishedAt: "2026-12-17T09:00:00Z",
  topic: "fuel",
  category: null,
  urgency: "high",
  source: null,
  why: "you buy diesel",
  matchReason: "commodity",
  matchedValue: "diesel",
  read: false,
  saved: false,
  facts: [],
  impact: null,
  implication: null,
};

describe("opening an item in place", () => {
  it("shows the summary and why it matters without leaving the list, and fetches the item", async () => {
    const user = userEvent.setup();
    mocks.feed.mockResolvedValue({ items: [EVENT], total: 1, offset: 0, limit: 25 });
    mocks.event.mockResolvedValue({
      ...EVENT,
      summary: "OGRA raised diesel by Rs5 from 16 December.",
      implication: {
        whyItMatters: "Delivery costs rise with every litre.",
        whatToWatch: "The next review on 31 December.",
        suggestedActions: [],
        basis: [],
        confidence: "medium",
        label: "A reading for businesses like yours.",
      },
    });
    mount();

    const toggle = await screen.findByRole("button", { name: "Open Diesel up Rs5 a litre here" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    await user.click(toggle);

    // The summary is one paragraph; "OGRA" in it carries the glossary's explanation.
    expect(
      await screen.findByText((_, element) => element?.tagName === "P" && visibleText(element) === "OGRA raised diesel by Rs5 from 16 December.")
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "OGRA" })).toBeInTheDocument();
    expect(screen.getByText("Delivery costs rise with every litre.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the full page" })).toHaveAttribute("href", "/feed/7");
    expect(mocks.event).toHaveBeenCalledWith(7);
    expect(screen.getByRole("button", { name: "Close Diesel up Rs5 a litre" })).toHaveAttribute("aria-expanded", "true");
  });
});

describe("new since your last visit", () => {
  it("draws one line under what is new, and says how many", async () => {
    mocks.feed.mockResolvedValue({
      items: [
        { ...EVENT, id: 1, title: "First new", isNew: true },
        { ...EVENT, id: 2, title: "Second new", isNew: true },
        { ...EVENT, id: 3, title: "Seen before", isNew: false },
      ],
      total: 3,
      offset: 0,
      limit: 25,
    });
    mount();
    const line = await screen.findByRole("separator", { name: "2 new since your last visit" });
    expect(line).toBeInTheDocument();
    expect(screen.getAllByRole("separator")).toHaveLength(1);
  });

  it("draws nothing when everything is new or nothing is", async () => {
    const { dividerIndex } = await import("@/components/ui/new-divider");
    expect(dividerIndex([{ isNew: true }, { isNew: true }])).toBe(-1);
    expect(dividerIndex([{ isNew: false }, { isNew: true }])).toBe(-1);
    expect(dividerIndex([{ isNew: true }, { isNew: false }])).toBe(1);
    expect(dividerIndex([])).toBe(-1);
  });
});

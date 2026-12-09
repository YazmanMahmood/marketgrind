import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import AskPage from "@/app/(app)/ask/page";
import DependenciesPage from "@/app/(app)/dependencies/page";
import EvaluatePage from "@/app/(app)/evaluate/page";
import type { Dependencies } from "@/lib/types";

/**
 * Every box says what it is for.
 *
 * Three pages open with a single box and nothing naming it: a placeholder
 * reads as a name until the first character is typed, and a screen reader
 * never hears it at all. "edit text" is what a reader with one was told at
 * the top of the page that asks the most of them.
 *
 * Found by label, as a reader would find them, so that a box that loses
 * its name fails here rather than in somebody's screen reader.
 */

const mocks = vi.hoisted(() => ({
  askSuggestions: vi.fn(),
  ask: vi.fn(),
  evaluate: vi.fn(),
  dependencies: vi.fn(),
  addDependency: vi.fn(),
  toggleDependency: vi.fn(),
}));

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return { ...original, api: { ...mocks } };
});
vi.mock("next/navigation", () => ({
  usePathname: () => "/ask",
  useSearchParams: () => new URLSearchParams(),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));
// The chart is echarts behind a canvas, which jsdom does not have.
vi.mock("@/components/charts", () => ({ PriceHistoryChart: () => null }));

const DEPENDENCIES: Dependencies = {
  industry: "construction",
  industryLabel: "Construction",
  rangeKey: "3m",
  ranges: ["1m", "3m"],
  items: [],
  available: [],
};

function mount(page: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{page}</QueryClientProvider>);
}

afterEach(() => {
  vi.clearAllMocks();
});

describe("the single boxes are named", () => {
  it("names the idea box on the evaluate page", () => {
    mount(<EvaluatePage />);
    expect(screen.getByLabelText("Your idea")).toBeInTheDocument();
  });

  it("names the question box on the ask page", () => {
    mocks.askSuggestions.mockResolvedValue([]);
    mount(<AskPage />);
    expect(screen.getByLabelText("Your question")).toBeInTheDocument();
  });

  it("names the box for adding something you buy", async () => {
    const user = userEvent.setup();
    mocks.dependencies.mockResolvedValue(DEPENDENCIES);
    mount(<DependenciesPage />);

    // An empty list offers "Edit list" twice, in the header and in the
    // empty state. Either opens the same form.
    const [edit] = await screen.findAllByRole("button", { name: "Edit list" });
    await user.click(edit);
    expect(screen.getByLabelText("Something you buy")).toBeInTheDocument();
  });
});

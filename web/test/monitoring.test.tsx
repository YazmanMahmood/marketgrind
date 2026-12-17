import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { MonitoringSection as MonitoringPage } from "@/components/sections/monitoring";
import type { Monitoring, MonitoringRule } from "@/lib/types";

/**
 * The Monitoring Settings page.
 *
 * What it must get right: the rules appear in the matcher's order with the
 * terms actually compared, industry defaults are shown but told apart from
 * what the reader typed, and saving the keywords adopts the server's
 * cleaned list rather than keeping the typing.
 */

const mocks = vi.hoisted(() => ({
  monitoring: vi.fn(),
  saveKeywords: vi.fn(),
  replace: vi.fn(),
  searchParams: new URLSearchParams(),
}));

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...original,
    api: { monitoring: mocks.monitoring, saveKeywords: mocks.saveKeywords },
  };
});
vi.mock("next/navigation", () => ({
  usePathname: () => "/monitoring",
  useSearchParams: () => mocks.searchParams,
  useRouter: () => ({ push: vi.fn(), replace: mocks.replace }),
}));

function rule(patch: Partial<MonitoringRule> & { reason: string }): MonitoringRule {
  return { terms: [], defaultTerms: [], matched: 0, top: [], editAt: "/settings", ...patch };
}

const DATA: Monitoring = {
  rules: [
    rule({ reason: "company", terms: ["Lucky Cement"], matched: 3, top: [{ value: "Lucky Cement", count: 3 }], editAt: "/competitors" }),
    rule({ reason: "dependency", terms: ["diesel"], defaultTerms: ["cement", "steel"], matched: 5, top: [{ value: "diesel", count: 4 }, { value: "cement", count: 1 }] }),
    rule({ reason: "city", terms: ["Lahore"] }),
    rule({ reason: "industry", terms: ["Construction"] }),
    rule({ reason: "keyword", editAt: null }),
    rule({ reason: "topic", terms: ["fuel"], matched: 6, top: [{ value: "fuel", count: 6 }] }),
  ],
  total: 14,
  windowDays: 30,
  windowChoices: [30, 90, 180, 365],
  keywordsText: "",
  industryLabel: "Construction",
};

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MonitoringPage />
    </QueryClientProvider>
  );
}

afterEach(() => {
  vi.clearAllMocks();
  mocks.searchParams = new URLSearchParams();
});

describe("the monitoring page", () => {
  it("lists the rules in the matcher's order with what each watches", async () => {
    mocks.monitoring.mockResolvedValue(DATA);
    mount();

    const headings = await screen.findAllByRole("heading", { level: 2 });
    expect(headings.map((h) => h.textContent)).toEqual([
      "1. A company you track",
      "2. Something you buy or sell",
      "3. A city you operate in",
      "4. Your own sector",
      "5. A term you asked us to watch",
      "6. A topic you follow",
    ]);
    expect(screen.getByText(/14 items matched you in the last 30 days/)).toBeInTheDocument();
  });

  it("tells industry defaults apart from what the reader typed", async () => {
    mocks.monitoring.mockResolvedValue(DATA);
    mount();

    const card = (await screen.findByText("2. Something you buy or sell")).closest("li") as HTMLElement;
    expect(within(card).getByText("diesel")).toBeInTheDocument();
    expect(within(card).getByText("cement")).toBeInTheDocument();
    expect(within(card).getByText(/come from your industry/)).toBeInTheDocument();
    expect(within(card).getByText(/fired 5 times/)).toBeInTheDocument();
    expect(within(card).getByText(/diesel \(4\)/)).toBeInTheDocument();
  });

  it("sends the reader where each rule is changed, and keeps the keywords here", async () => {
    mocks.monitoring.mockResolvedValue(DATA);
    mount();

    const company = (await screen.findByText("1. A company you track")).closest("li") as HTMLElement;
    expect(within(company).getByRole("link", { name: /Change/ })).toHaveAttribute("href", "/competitors");
    const keyword = screen.getByText("5. A term you asked us to watch").closest("li") as HTMLElement;
    expect(within(keyword).queryByRole("link", { name: /Change/ })).not.toBeInTheDocument();
    expect(within(keyword).getByText("did not fire")).toBeInTheDocument();
  });

  it("saves the keywords and adopts the server's cleaned list", async () => {
    mocks.monitoring.mockResolvedValue(DATA);
    mocks.saveKeywords.mockResolvedValue({
      terms: ["cpec", "ring road"],
      matched: 2,
      message: "Watching 2 terms. 2 more item(s) now match.",
    });
    mount();

    const box = await screen.findByLabelText(/Terms to watch for/);
    await userEvent.type(box, "CPEC, cpec, Ring Road.");
    await userEvent.click(screen.getByRole("button", { name: "Save terms" }));

    await waitFor(() => expect(mocks.saveKeywords).toHaveBeenCalledWith("CPEC, cpec, Ring Road."));
    expect(await screen.findByText("Watching 2 terms. 2 more item(s) now match.")).toBeInTheDocument();
    expect(box).toHaveValue("cpec, ring road");
  });

  it("puts the period in the URL", async () => {
    mocks.monitoring.mockResolvedValue(DATA);
    mount();

    await screen.findByText("1. A company you track");
    await userEvent.click(screen.getByRole("radio", { name: "3 months" }));
    expect(mocks.replace).toHaveBeenCalledWith("/monitoring?days=90", { scroll: false });
  });
});

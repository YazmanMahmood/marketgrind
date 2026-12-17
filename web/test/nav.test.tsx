import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it, vi } from "vitest";

import { Shell } from "@/components/shell";
import {
  MOBILE_MORE_ITEMS,
  MOBILE_TABS,
  NAV,
  READY_ROUTES,
  SECTIONS,
  sectionFor,
  tabFor,
} from "@/lib/nav";
import type { Me } from "@/lib/types";

/**
 * The navigation: six destinations, tabs inside four of them, and every
 * route held to a page on disk.
 *
 * Six is a rule, not a count that happened: a seventh item in the sidebar
 * is a decision about what the product leads with, and this test is where
 * that decision is made visible.
 */

const mocks = vi.hoisted(() => ({ pathname: "/overview" }));
vi.mock("next/navigation", () => ({
  usePathname: () => mocks.pathname,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));
vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...original,
    api: {
      ...original.api,
      feed: vi.fn().mockResolvedValue({ items: [], total: 3, unreadCount: 3, offset: 0, limit: 1 }),
    },
  };
});

const ME: Me = {
  id: 1,
  email: "someone@example.com",
  fullName: "Someone",
  companyName: "A Mill",
  isAdmin: false,
  csrfToken: "token",
  business: null,
};

function renderShell(pathname = "/overview") {
  mocks.pathname = pathname;
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <Shell me={ME}>
        <p>the page</p>
      </Shell>
    </QueryClientProvider>
  );
}

describe("the sidebar", () => {
  it("offers six destinations and no more", () => {
    expect(NAV).toHaveLength(1);
    expect(NAV[0].items.map((item) => item.label)).toEqual([
      "Today",
      "Feed",
      "Competitors",
      "Costs & prices",
      "Market",
      "Ask",
    ]);
    expect(NAV[0].items.every((item) => item.ready)).toBe(true);
  });

  it("links each one, and marks the current page", () => {
    renderShell("/costs/prices");
    const sidebar = screen.getAllByRole("navigation", { name: "Main" })[0];
    const links = Array.from(sidebar.querySelectorAll("a"));
    for (const item of NAV[0].items) {
      const link = links.find((a) => a.textContent?.includes(item.label));
      expect(link, item.label).toBeDefined();
      expect(link).toHaveAttribute("href", item.href);
    }
    const costs = links.find((a) => a.getAttribute("href") === "/costs");
    expect(costs).toHaveAttribute("aria-current", "page");
    expect(links.find((a) => a.getAttribute("href") === "/feed")).not.toHaveAttribute("aria-current");
  });

  it("shows the unread count on the feed and nowhere else", async () => {
    renderShell("/overview");
    const badges = await screen.findAllByLabelText("3 unread");
    expect(badges.length).toBeGreaterThan(0);
    expect(NAV[0].items.filter((item) => item.badge).map((item) => item.href)).toEqual(["/feed"]);
  });

  it("carries the account menu, not a theme toggle", () => {
    renderShell();
    expect(screen.getAllByRole("button", { name: /A Mill/ }).length).toBeGreaterThan(0);
    expect(screen.queryByRole("radiogroup")).toBeNull();
  });
});

describe("the sections", () => {
  it("draw their tabs above the page, with the current tab selected", () => {
    renderShell("/market/opportunities");
    expect(screen.getByRole("tablist", { name: "Market sections" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Opportunities" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tab", { name: "Markets" })).toHaveAttribute("aria-selected", "false");
  });

  it("draw nothing above a page that is not one of several", () => {
    renderShell("/feed");
    expect(screen.queryByRole("tablist")).toBeNull();
  });

  it("resolve a nested route to its section and tab", () => {
    expect(sectionFor("/costs/prices")?.label).toBe("Costs & prices");
    expect(tabFor("/costs/prices")?.label).toBe("Prices");
    expect(tabFor("/costs")?.label).toBe("What it costs you");
    expect(sectionFor("/feed/12")).toBeNull();
    expect(tabFor("/settings/account")?.label).toBe("Account and devices");
  });

  it("start each section at its own root", () => {
    for (const section of SECTIONS) {
      expect(section.tabs[0].href).toBe(section.root);
    }
  });
});

describe("the phone", () => {
  it("has a bottom bar of four destinations and More", () => {
    renderShell("/feed");
    expect(MOBILE_TABS.map((t) => t.label)).toEqual(["Today", "Feed", "Competitors", "Costs & prices"]);
    expect(screen.getByRole("button", { name: "More" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /open navigation/i })).toBeNull();
    expect(MOBILE_MORE_ITEMS.map((i) => i.label)).toEqual(["Market", "Ask", "Settings"]);
  });
});

describe("onboarding", () => {
  it("gets no navigation, only a way out", () => {
    renderShell("/onboarding");
    expect(screen.queryByRole("navigation", { name: "Main" })).toBeNull();
    expect(screen.getByRole("link", { name: "Save and finish later" })).toHaveAttribute("href", "/overview");
    expect(screen.getByText("the page")).toBeInTheDocument();
  });
});

describe("every route answers to the filesystem", () => {
  it("has a page behind each one it names", () => {
    for (const route of READY_ROUTES) {
      const page = resolve(process.cwd(), "app", "(app)", ...route.slice(1).split("/"), "page.tsx");
      expect(existsSync(page), `${route} has no page.tsx`).toBe(true);
    }
  });
});

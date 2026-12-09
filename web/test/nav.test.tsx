import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { Shell } from "@/components/shell";
import { NAV, READY_ROUTES } from "@/lib/nav";
import type { Me } from "@/lib/types";

/**
 * The navigation.
 *
 * `nav.ts` carries a `ready` flag per item and a comment explaining it: a
 * navigation item leading to an empty page promises a feature and delivers a
 * disappointment on every visit, so anything unbuilt is shown as text rather
 * than linked.
 *
 * That was a comment and a convention, which is to say it was one careless
 * `ready: true` away from being untrue. These tests make it a rule — and the
 * last one makes the flag answer to the filesystem rather than to whoever
 * edited it, so a route cannot claim to exist without a page behind it.
 */

vi.mock("next/navigation", () => ({
  usePathname: () => "/overview",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

const ME: Me = {
  id: 1,
  email: "someone@example.com",
  fullName: "Someone",
  companyName: "A Mill",
  isAdmin: false,
  csrfToken: "token",
  business: null,
};

function renderShell() {
  // The shell carries the sign-out button, which is a mutation.
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <Shell me={ME}>
        <p>the page</p>
      </Shell>
    </QueryClientProvider>
  );
}

describe("what the navigation offers", () => {
  it("links everything that is built", () => {
    renderShell();

    for (const item of NAV.flatMap((group) => group.items).filter((i) => i.ready)) {
      const links = screen.getAllByRole("link", { name: new RegExp(item.label, "i") });
      expect(links.length, `${item.label} should be a link`).toBeGreaterThan(0);
    }
  });

  it("does not link anything that is not", () => {
    renderShell();

    for (const item of NAV.flatMap((group) => group.items).filter((i) => !i.ready)) {
      const links = screen.queryAllByRole("link", {
        name: new RegExp(item.label, "i"),
      });
      expect(links, `${item.label} is unbuilt and must not be clickable`).toHaveLength(0);
    }
  });

  it("still names the unbuilt sections rather than hiding them", () => {
    // Hiding them would be the other way to avoid the disappointment, and a
    // worse one: the plan is real, and a reader who was told about a feature
    // should be able to see that it is coming.
    renderShell();

    for (const item of NAV.flatMap((group) => group.items).filter((i) => !i.ready)) {
      expect(screen.getAllByText(new RegExp(item.label, "i")).length).toBeGreaterThan(0);
    }
  });
});

describe("the ready flag answers to the filesystem", () => {
  it("has a page behind every route it calls ready", async () => {
    // The flag is hand-maintained, and the failure it allows is silent: an
    // item marked ready whose page was never written is a 404 reached from
    // the sidebar. Checked against the app directory so that the claim has
    // to be true rather than remembered.
    const { readdirSync, existsSync } = await import("node:fs");
    const { resolve } = await import("node:path");

    // From the working directory rather than `import.meta.url`: under the
    // test transform that is not a file URL, and resolving it throws.
    // One level of nesting too: /analysis/competitive is a directory
    // inside a directory, and a route that exists must count as existing.
    const built = new Set<string>();
    for (const group of ["app/(app)", "app/(auth)"]) {
      const dir = resolve(process.cwd(), group);
      if (!existsSync(dir)) continue;
      for (const entry of readdirSync(dir, { withFileTypes: true })) {
        if (!entry.isDirectory()) continue;
        built.add(`/${entry.name}`);
        for (const child of readdirSync(resolve(dir, entry.name), { withFileTypes: true })) {
          if (child.isDirectory()) built.add(`/${entry.name}/${child.name}`);
        }
      }
    }
    expect(built.size, "found no route directories -- is the path right?").toBeGreaterThan(5);

    const claimed = READY_ROUTES.filter((route) => !built.has(route));
    expect(claimed, "nav says these are ready but no page exists").toEqual([]);
  });
});

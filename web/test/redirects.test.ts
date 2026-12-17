import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import { REDIRECTS } from "@/lib/redirects";

/**
 * Every address a page had before the rebuild still answers.
 *
 * The old route must have no page of its own (or the redirect would never
 * fire), and the new one must exist. A redirect to a page that moved
 * again is a 404 with an extra hop.
 */
const OLD = [
  "/impact", "/facts", "/dependencies", "/companies", "/analysis/competitive",
  "/markets", "/analysis/market", "/opportunities", "/reports",
  "/alerts", "/newsletters", "/monitoring", "/sources",
];

function pageFor(route: string): string {
  return resolve(process.cwd(), "app", "(app)", ...route.split("#")[0].slice(1).split("/"), "page.tsx");
}

describe("the old addresses", () => {
  it("are all redirected", () => {
    expect(REDIRECTS.map((r) => r.from).sort()).toEqual([...OLD].sort());
  });

  it.each(REDIRECTS.map((r) => [r.from, r.to]))("%s goes to %s, which exists", (from, to) => {
    expect(existsSync(pageFor(from)), `${from} still has a page, so the redirect would never fire`).toBe(false);
    expect(existsSync(pageFor(to)), `${to} has no page`).toBe(true);
  });

  it("are served permanently by next.config", async () => {
    const config = (await import("../next.config")).default;
    const served = await config.redirects!();
    expect(served.map((r) => r.source).sort()).toEqual(REDIRECTS.map((r) => r.from).sort());
    expect(served.every((r) => r.permanent)).toBe(true);
  });
});

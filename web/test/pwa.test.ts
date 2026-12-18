import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { keyBytes } from "@/components/push-card";

/**
 * The service worker keeps only the offline page and opens notifications
 * only on this site. Read as text: what it must never do is easy to state.
 */
const worker = readFileSync(join(__dirname, "..", "public", "sw.js"), "utf8");
const proxy = readFileSync(join(__dirname, "..", "proxy.ts"), "utf8");

describe("the service worker", () => {
  it("caches only the offline page, never what a reader sees", () => {
    expect(worker.match(/cache\.(add|put|addAll)\(/g)).toEqual(["cache.add("]);
    expect(worker).toContain("cache.add(OFFLINE)");
    expect(worker).toContain('event.request.mode !== "navigate"');
  });

  it("opens a notification only on this site", () => {
    expect(worker).toContain('raw.startsWith("/") && !raw.startsWith("//")');
  });

  it("is allowed by the content security policy", () => {
    expect(proxy).toContain("\"worker-src 'self'\"");
    expect(proxy).toContain("|sw.js|offline.html|");
  });
});

describe("the push key", () => {
  it("decodes base64url into bytes", () => {
    expect(Array.from(keyBytes("AQID_-8"))).toEqual([1, 2, 3, 255, 239]);
  });
});

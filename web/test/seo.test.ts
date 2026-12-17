import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join, relative, resolve } from "node:path";
import { describe, expect, it } from "vitest";

import { metadata as appMetadata } from "@/app/(app)/layout";
import manifest from "@/app/manifest";
import robots from "@/app/robots";
import sitemap from "@/app/sitemap";
import { PRIVATE_PREFIXES, PUBLIC_ROUTES, SITE_URL } from "@/lib/site";

/**
 * What a search engine is told.
 *
 * The private pages are a reader's own business. Two things keep them out
 * of an index — `robots.txt` and the `noindex` on the `(app)` layout — and
 * both answer to the filesystem here, so that a new page under `(app)` is
 * covered the day it is added and a public page is never disallowed by
 * accident. The sitemap is held to the same rule from the other side:
 * everything in it must exist and must be public.
 */

const APP = resolve(process.cwd(), "app");

function pageRoutes(dir: string, group: string | null = null): Array<[string, string | null]> {
  if (!existsSync(dir)) return [];
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) {
      const nextGroup = entry.name.startsWith("(") ? entry.name : group;
      return pageRoutes(path, nextGroup);
    }
    if (entry.name !== "page.tsx") return [];
    const segments = relative(APP, dir)
      .split(/[\\/]/)
      .filter((segment) => segment && !segment.startsWith("("));
    return [[`/${segments.join("/")}`, group]];
  });
}

function disallowed(route: string): boolean {
  return PRIVATE_PREFIXES.some((prefix) => {
    const bare = prefix.replace(/\/$/, "");
    return route === bare || route.startsWith(`${bare}/`);
  });
}

describe("robots.txt", () => {
  const rules = robots().rules;
  const rule = Array.isArray(rules) ? rules[0] : rules;

  it("disallows every page behind the sign-in", () => {
    const privatePages = pageRoutes(APP).filter(([, group]) => group === "(app)");
    expect(privatePages.length).toBeGreaterThan(15);
    for (const [route] of privatePages) {
      expect(disallowed(route), `${route} should be disallowed`).toBe(true);
    }
  });

  it("allows every public page", () => {
    for (const route of PUBLIC_ROUTES) {
      expect(disallowed(route), `${route} should be crawlable`).toBe(false);
    }
    expect(rule.allow).toBe("/");
  });

  it("keeps the API, the admin portal and the email pages out", () => {
    for (const route of ["/api/v1/me", "/admin/login", "/unsubscribe", "/settings/email"]) {
      expect(disallowed(route), route).toBe(true);
    }
  });

  it("names the sitemap at the public origin", () => {
    expect(robots().sitemap).toBe(`${SITE_URL}/sitemap.xml`);
  });
});

describe("sitemap.xml", () => {
  it("lists exactly the public pages, each of which exists", () => {
    const listed = sitemap().map((entry) => entry.url);
    expect(listed).toEqual(PUBLIC_ROUTES.map((route) => `${SITE_URL}${route}`));

    const built = new Set(pageRoutes(APP).map(([route]) => route));
    for (const route of PUBLIC_ROUTES) {
      expect(built.has(route), `${route} has no page.tsx`).toBe(true);
    }
  });

  it("lists nothing private", () => {
    for (const entry of sitemap()) {
      const path = entry.url.slice(SITE_URL.length);
      expect(disallowed(path), `${path} is in the sitemap and disallowed`).toBe(false);
    }
  });
});

describe("the signed-in pages", () => {
  it("are marked noindex", () => {
    const robotsRule = appMetadata.robots;
    expect(robotsRule).toBeTypeOf("object");
    expect((robotsRule as { index?: boolean }).index).toBe(false);
    expect((robotsRule as { follow?: boolean }).follow).toBe(false);
  });
});

describe("the web manifest", () => {
  it("points at icons that are shipped", () => {
    const icons = manifest().icons ?? [];
    expect(icons.length).toBeGreaterThanOrEqual(3);
    for (const icon of icons) {
      const file = resolve(process.cwd(), "public", icon.src.replace(/^\//, ""));
      expect(existsSync(file), `${icon.src} is missing from public/`).toBe(true);
    }
    expect(icons.some((icon) => icon.purpose === "maskable")).toBe(true);
  });

  it("starts in the application, within the site's scope", () => {
    const m = manifest();
    expect(m.start_url).toBe("/overview");
    expect(m.scope).toBe("/");
    expect(m.display).toBe("standalone");
  });
});

describe("the content-security policy", () => {
  const source = readFileSync(resolve(process.cwd(), "proxy.ts"), "utf8");

  it("permits scripts by nonce, never by 'unsafe-inline'", () => {
    // The template literal in the code, not the one quoted in the comment
    // above it: the code's line begins with whitespace and a backtick.
    const scriptSrc = source.match(/^\s*`script-src[^`]*`/m)?.[0] ?? "";
    expect(scriptSrc).toContain("'nonce-${nonce}'");
    expect(scriptSrc).toContain("'strict-dynamic'");
    expect(scriptSrc).not.toContain("'unsafe-inline'");
  });

  it("refuses framing and plugins", () => {
    expect(source).toContain("frame-ancestors 'none'");
    expect(source).toContain("object-src 'none'");
  });

  it("is not also set as a fixed header, which would override the nonce", () => {
    const config = readFileSync(resolve(process.cwd(), "next.config.ts"), "utf8");
    expect(config).not.toMatch(/key:\s*"Content-Security-Policy"/);
  });
});

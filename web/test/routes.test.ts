import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join, relative, resolve } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * Every link in the product leads to a page.
 *
 * `nav.test.tsx` holds the sidebar to this. The links inside pages had no
 * such rule, and one of them — "Fill that in now", shown when an estimate
 * needs a figure from the profile — pointed at `/profile`, a route that was
 * renamed to `/settings` before the page that linked to it was written. It
 * was reachable only when an impact could not be priced, which is to say it
 * was a 404 waiting for exactly the reader who most needed the page.
 *
 * So the rule answers to the filesystem: every `href="/..."` literal in the
 * app and the components must have a `page.tsx` behind it. Two routes are
 * still served by the Python backend and are allowed by name.
 */

const APP = resolve(process.cwd(), "app");
const SCANNED = ["app", "components"].map((dir) => resolve(process.cwd(), dir));

/** Routes that exist, but not in this tree: the backend still serves them. */
const SERVED_ELSEWHERE = new Set(["/unsubscribe", "/settings/email"]);

function tsxFiles(dir: string): string[] {
  if (!existsSync(dir)) return [];
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) return tsxFiles(path);
    return entry.name.endsWith(".tsx") ? [path] : [];
  });
}

/**
 * The routes the app directory serves, with route groups like `(app)`
 * dropped and every dynamic segment written as `[id]`, so that a link to
 * `/feed/${event.id}` and the directory `feed/[id]` compare equal.
 */
function builtRoutes(): Set<string> {
  const routes = new Set<string>();
  for (const file of tsxFiles(APP)) {
    if (!file.endsWith("page.tsx")) continue;
    const segments = relative(APP, file)
      .split(/[\\/]/)
      .slice(0, -1)
      .filter((segment) => !segment.startsWith("("))
      .map((segment) => (segment.startsWith("[") ? "[id]" : segment));
    routes.add(`/${segments.join("/")}`);
  }
  return routes;
}

/**
 * Every `href` whose value is written in the source and starts with `/`:
 * a plain string, or a template with `${...}` in it. A template segment
 * holding an expression is a dynamic segment, written as `[id]`; the query
 * string is not part of the route and is dropped.
 */
function linkedRoutes(file: string): string[] {
  const source = readFileSync(file, "utf8");
  const routes: string[] = [];
  for (const match of source.matchAll(/href=(?:"([^"]*)"|\{`([^`]*)`\})/g)) {
    const raw = match[1] ?? match[2];
    if (!raw.startsWith("/")) continue;
    // A link to the API is a file download served by FastAPI, not a page.
    if (raw.startsWith("/api/")) continue;
    const path = raw.split(/[?#]/)[0];
    const segments = path
      .split("/")
      .slice(1)
      .map((segment) => (segment.includes("${") ? "[id]" : segment));
    routes.push(`/${segments.join("/")}`);
  }
  return routes;
}

describe("every link leads to a page", () => {
  it("has a page.tsx behind every href written into the app", () => {
    const built = builtRoutes();
    expect(built.size, "found no pages -- is the path right?").toBeGreaterThan(10);

    const broken: string[] = [];
    let seen = 0;
    for (const file of SCANNED.flatMap(tsxFiles)) {
      for (const route of linkedRoutes(file)) {
        seen += 1;
        if (built.has(route) || SERVED_ELSEWHERE.has(route)) continue;
        broken.push(`${relative(process.cwd(), file)} -> ${route}`);
      }
    }

    // If the scan found nothing the regex has rotted, and a rule that
    // checks nothing passes for ever.
    expect(seen, "found no links at all -- the href pattern no longer matches").toBeGreaterThan(20);
    expect(broken, "these links lead nowhere").toEqual([]);
  });

  it("links the profile prompt to the settings page", () => {
    // The one that was wrong. Kept by name so that a rename of /settings
    // fails here with the reason, not only in the sweep above.
    const source = readFileSync(resolve(APP, "(app)", "feed", "[id]", "page.tsx"), "utf8");
    expect(source).not.toContain('href="/profile"');
    expect(source).toContain('href="/settings#costs"');
  });
});

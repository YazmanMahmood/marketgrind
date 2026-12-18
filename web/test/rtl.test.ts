import { readFileSync, readdirSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * The shell is written in logical properties only, so a right-to-left
 * reader (Urdu is next) gets a mirrored interface for free. `pl-` and
 * `ml-` are the two that creep back in; this is the net.
 */
const FILES = [
  "components/shell.tsx",
  "components/account-menu.tsx",
  "components/mobile-nav.tsx",
  "components/section-tabs.tsx",
  "components/theme-toggle.tsx",
  "components/public-shell.tsx",
  "components/style-guide.tsx",
  ...readdirSync(resolve(process.cwd(), "components/ui")).map((name) => `components/ui/${name}`),
];
const PHYSICAL =
  /(?:^|[\s"'`])(?:[a-z-]+:)*-?(?:pl|pr|ml|mr|left|right|border-l|border-r|rounded-l|rounded-r|text-left|text-right|inset-l|inset-r)-/;

describe("the shell uses logical properties", () => {
  it.each(FILES)("%s has no left or right utilities", (file) => {
    const source = readFileSync(resolve(process.cwd(), file), "utf8");
    const hits = source.split("\n").filter((line) => PHYSICAL.test(line));
    expect(hits, hits.join("\n")).toEqual([]);
  });
});

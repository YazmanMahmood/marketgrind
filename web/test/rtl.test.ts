import { readFileSync, readdirSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * The shell is written in logical properties only, so a right-to-left
 * reader (Urdu is next) gets a mirrored interface for free. `pl-` and
 * `ml-` are the two that creep back in; this is the net.
 */
function walk(dir: string): string[] {
  return readdirSync(resolve(process.cwd(), dir), { withFileTypes: true }).flatMap((entry) =>
    entry.isDirectory() ? walk(`${dir}/${entry.name}`) : entry.name.endsWith(".tsx") ? [`${dir}/${entry.name}`] : []
  );
}

/** Every page and component: the whole interface is written in logical properties. */
const FILES = [...walk("app"), ...walk("components")];
const PHYSICAL =
  /(?:^|[\s"'`])(?:[a-z-]+:)*-?(?:pl|pr|ml|mr|left|right|border-l|border-r|rounded-l|rounded-r|text-left|text-right|inset-l|inset-r)-/;

describe("the shell uses logical properties", () => {
  it.each(FILES)("%s has no left or right utilities", (file) => {
    const source = readFileSync(resolve(process.cwd(), file), "utf8");
    const hits = source.split("\n").filter((line) => PHYSICAL.test(line));
    expect(hits, hits.join("\n")).toEqual([]);
  });
});

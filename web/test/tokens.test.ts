import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * The design tokens, held to WCAG 2.2 AA.
 *
 * Read from `app/globals.css` itself, not from a copy: a value changed in
 * the stylesheet fails here the same day. Text pairs need 4.5:1; borders
 * on controls, the meaning colours used for dots and bars, the focus ring
 * and the chart neutral need 3:1. Both modes.
 */

const css = readFileSync(resolve(process.cwd(), "app/globals.css"), "utf8");

function block(selector: string): Record<string, string> {
  const start = css.indexOf(`${selector} {`);
  expect(start, `${selector} block`).toBeGreaterThan(-1);
  const end = css.indexOf("\n}", start);
  const out: Record<string, string> = {};
  for (const match of css.slice(start, end).matchAll(/--([a-z-]+):\s*(#[0-9a-f]{6})/gi)) {
    out[match[1]] = match[2].toLowerCase();
  }
  return out;
}

function luminance(hex: string): number {
  const channel = (c: number) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
  const [r, g, b] = [1, 3, 5].map((i) => channel(parseInt(hex.slice(i, i + 2), 16) / 255));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

const TEXT_PAIRS: Array<[string, string]> = [
  ["text", "bg"], ["text", "surface"], ["text", "sunken"],
  ["text-muted", "bg"], ["text-muted", "surface"], ["text-muted", "sunken"],
  ["text-subtle", "bg"], ["text-subtle", "surface"], ["text-subtle", "sunken"],
  ["on-primary", "primary"],
  ["negative-text", "surface"], ["negative-text", "negative-soft"], ["negative-text", "bg"],
  ["positive-text", "surface"], ["positive-text", "positive-soft"], ["positive-text", "bg"],
  ["attention-text", "surface"], ["attention-text", "attention-soft"], ["attention-text", "bg"],
];

const UI_PAIRS: Array<[string, string]> = [
  ["border-control", "surface"], ["border-control", "sunken"],
  ["negative", "surface"], ["positive", "surface"], ["attention", "surface"],
  ["chart-neutral", "surface"],
  ["focus", "bg"], ["focus", "surface"], ["focus", "sunken"], ["primary", "bg"],
  // Stage 3 added the list row's dot on a hovered (sunken) row, the
  // badge grounds' own borders, and the chart neutral on the page ground.
  ["negative", "sunken"], ["positive", "sunken"], ["chart-neutral", "sunken"],
  // Attention is not among them: no dot or mark is drawn in it on the
  // page ground, and the token is the brief's own value.
  ["negative", "bg"], ["positive", "bg"], ["chart-neutral", "bg"],
];

describe.each([
  ["light", ":root"],
  ["dark", ".dark"],
])("%s mode", (_mode, selector) => {
  const tokens = block(selector);

  it("defines every token", () => {
    for (const name of [
      "bg", "surface", "sunken", "border", "border-control", "text", "text-muted",
      "text-subtle", "primary", "on-primary", "negative", "negative-text", "negative-soft",
      "positive", "positive-text", "positive-soft", "attention", "attention-text",
      "attention-soft", "chart-neutral", "focus",
    ]) {
      expect(tokens[name], name).toMatch(/^#[0-9a-f]{6}$/);
    }
  });

  it.each(TEXT_PAIRS)("text %s on %s reads at 4.5:1", (fg, bg) => {
    expect(contrast(tokens[fg], tokens[bg])).toBeGreaterThanOrEqual(4.5);
  });

  it.each(UI_PAIRS)("%s against %s is visible at 3:1", (fg, bg) => {
    expect(contrast(tokens[fg], tokens[bg])).toBeGreaterThanOrEqual(3);
  });
});

describe("the stylesheet's own rules", () => {
  it("sets color-scheme per mode, never as light dark on html", () => {
    expect(css).not.toMatch(/color-scheme:\s*light dark/);
    const root = css.slice(css.indexOf(":root {"), css.indexOf("\n}", css.indexOf(":root {")));
    const dark = css.slice(css.indexOf(".dark {"), css.indexOf("\n}", css.indexOf(".dark {")));
    expect(root).toContain("color-scheme: light");
    expect(dark).toContain("color-scheme: dark");
  });

  it("keys dark mode on the class alone", () => {
    expect(css).not.toContain("data-theme");
    expect(css).not.toContain("prefers-color-scheme");
  });

  it("does not reshape focused elements", () => {
    const start = css.indexOf(":focus-visible {");
    const focus = css.slice(start, css.indexOf("\n}", start));
    expect(focus).not.toContain("border-radius");
    expect(focus).toContain("outline: 2px solid var(--focus)");
  });
});

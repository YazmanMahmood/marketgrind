import { afterEach, describe, expect, it } from "vitest";

import { LIGHT_CHART, axisStyle, chartBase, readChartPalette } from "@/lib/chart-theme";

/**
 * The chart theme reads the stylesheet. In jsdom there is no stylesheet,
 * so the variables are set on the root by hand: what matters is that the
 * theme reads them and that a chart drawn from it carries no colour of
 * its own.
 */
function setVars(vars: Record<string, string>) {
  for (const [name, value] of Object.entries(vars)) {
    document.documentElement.style.setProperty(name, value);
  }
}

afterEach(() => {
  document.documentElement.removeAttribute("style");
  document.documentElement.classList.remove("dark");
});

describe("the chart theme", () => {
  it("falls back to the light values with no stylesheet", () => {
    const palette = readChartPalette();
    expect(palette.text).toBe(LIGHT_CHART.text);
    expect(palette.neutral).toBe(LIGHT_CHART.neutral);
  });

  it("reads the dark values when the root carries them", () => {
    document.documentElement.classList.add("dark");
    setVars({ "--text": "#ecebe6", "--border": "#2f312d", "--surface": "#1e1f1d", "--chart-neutral": "#6f726a" });
    const palette = readChartPalette();
    expect(palette.text).toBe("#ecebe6");
    expect(palette.border).toBe("#2f312d");
    expect(palette.surface).toBe("#1e1f1d");
    expect(palette.neutral).toBe("#6f726a");
  });

  it("draws neutral first, grid lines in border, no ground and a menu-shaped tooltip", () => {
    const base = chartBase(LIGHT_CHART);
    expect(base.backgroundColor).toBe("transparent");
    expect((base.color as string[])[0]).toBe(LIGHT_CHART.neutral);
    const tooltip = base.tooltip as { backgroundColor: string; borderColor: string; extraCssText: string };
    expect(tooltip.backgroundColor).toBe(LIGHT_CHART.surface);
    expect(tooltip.borderColor).toBe(LIGHT_CHART.border);
    expect(tooltip.extraCssText).toContain("--shadow-float");
    const axis = axisStyle(LIGHT_CHART, true);
    expect(axis.splitLine.lineStyle.color).toBe(LIGHT_CHART.border);
    expect(axis.axisLabel.overflow).toBe("truncate");
    expect(axis.axisLabel.fontFamily).toBe(LIGHT_CHART.font);
  });
});

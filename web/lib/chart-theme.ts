import type { EChartsOption } from "echarts";
import { useSyncExternalStore } from "react";

import { getResolvedTheme, getServerTheme, subscribeTheme } from "@/lib/theme";

/**
 * The chart theme, read from the stylesheet.
 *
 * ECharts paints with literal colours and cannot inherit a CSS variable
 * the way a `<div>` can, so the palette is read out of the document's
 * computed style on every render and read again when the dark class
 * changes. The font is read too: ECharts measures text on a canvas, and a
 * canvas does not understand "inherit", so a label measured in the wrong
 * face is a label that clips. That was the cut-off "Commodity Prices".
 */
export interface ChartPalette {
  text: string;
  muted: string;
  subtle: string;
  border: string;
  surface: string;
  positive: string;
  negative: string;
  attention: string;
  neutral: string;
  font: string;
}

/** Light values, for the server and for a document with no stylesheet. */
export const LIGHT_CHART: ChartPalette = {
  text: "#1f211f",
  muted: "#555953",
  subtle: "#696d67",
  border: "#e6e3db",
  surface: "#ffffff",
  positive: "#5f7a4e",
  negative: "#b5603f",
  attention: "#b8872e",
  neutral: "#8c887d",
  font: "Inter, ui-sans-serif, system-ui, sans-serif",
};

const VARIABLES: Record<Exclude<keyof ChartPalette, "font">, string> = {
  text: "--text",
  muted: "--text-muted",
  subtle: "--text-subtle",
  border: "--border",
  surface: "--surface",
  positive: "--positive",
  negative: "--negative",
  attention: "--attention",
  neutral: "--chart-neutral",
};

export function readChartPalette(): ChartPalette {
  if (typeof document === "undefined") return LIGHT_CHART;
  const style = getComputedStyle(document.documentElement);
  const out = { ...LIGHT_CHART };
  for (const key of Object.keys(VARIABLES) as Array<keyof typeof VARIABLES>) {
    const value = style.getPropertyValue(VARIABLES[key]).trim();
    if (value) out[key] = value;
  }
  const font = getComputedStyle(document.body).fontFamily;
  if (font) out.font = font;
  return out;
}

/** The palette the page is painted in now, re-read when the theme flips. */
export function useChartPalette(): ChartPalette {
  useSyncExternalStore(subscribeTheme, getResolvedTheme, getServerTheme);
  return readChartPalette();
}

/**
 * What every chart starts from: no ground of its own, no border, grid
 * lines in `border`, and a tooltip styled like the menus. Charts are
 * neutral by default; a series takes `positive` or `negative` only when
 * the direction means something to the reader.
 */
export function chartBase(palette: ChartPalette): EChartsOption {
  return {
    backgroundColor: "transparent",
    // ECharts writes a description of the series onto the container for
    // assistive technology. The decal patterns are off: colour is never
    // the only channel here already.
    aria: { enabled: true, decal: { show: false } },
    animationDuration: 300,
    animationEasing: "cubicOut",
    textStyle: { fontFamily: palette.font, fontSize: 11, color: palette.muted },
    color: [palette.neutral, palette.negative, palette.positive, palette.attention],
    grid: { left: 8, right: 12, top: 16, bottom: 8, containLabel: true },
    tooltip: {
      trigger: "axis",
      backgroundColor: palette.surface,
      borderColor: palette.border,
      borderWidth: 1,
      padding: [8, 10],
      textStyle: { color: palette.text, fontSize: 12, fontFamily: palette.font },
      extraCssText: "box-shadow: var(--shadow-float); border-radius: 8px;",
    },
  };
}

export function axisStyle(palette: ChartPalette, showLabels: boolean) {
  return {
    axisLine: { lineStyle: { color: palette.border } },
    axisTick: { show: false },
    axisLabel: {
      show: showLabels,
      color: palette.subtle,
      fontSize: 10,
      fontFamily: palette.font,
      // A label wider than this is cut with an ellipsis rather than
      // drawn off the edge of the chart.
      overflow: "truncate" as const,
      width: 140,
    },
    splitLine: { lineStyle: { color: palette.border, type: "dashed" as const } },
  };
}

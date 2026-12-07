"use client";

import ReactECharts from "echarts-for-react";
import type { EChartsOption } from "echarts";

import { fullDate, percent, shortDate } from "@/lib/format";
import type { DependencyHistory, Indicator } from "@/lib/types";

/**
 * Charts.
 *
 * Two rules, both inherited from the backend and neither negotiable:
 *
 *   **Nothing is drawn that was not measured.** Every point comes from
 *   `extracted_facts` — a figure printed in an article and checked against
 *   its text before it was stored. There is no interpolation, no smoothing
 *   between known values and no synthetic series. A gap in a line is a week
 *   nobody published a figure, and it should look like one.
 *
 *   **A series with fewer than two points is not drawn.** One figure is a
 *   dot; rendering it as a flat line asserts a stability the data does not
 *   show. The backend already marks these `plottable: false` and the caller
 *   shows a note instead.
 *
 * The theme is set here rather than per chart so every chart in the product
 * shares one visual language: ivory ground, hairline axes, one accent that
 * means something.
 */

const INK = "#292b29";
const MUTED = "#5d615b";
const SUBTLE = "#8a8d86";
const LINE = "#e5e3dc";
const OLIVE = "#78836a";
const TERRACOTTA = "#b87556";

const BASE: EChartsOption = {
  backgroundColor: "transparent",
  textStyle: { fontFamily: "inherit", fontSize: 11, color: MUTED },
  grid: { left: 8, right: 12, top: 16, bottom: 8, containLabel: true },
  tooltip: {
    trigger: "axis",
    backgroundColor: "#ffffff",
    borderColor: LINE,
    borderWidth: 1,
    padding: [6, 10],
    textStyle: { color: INK, fontSize: 12 },
    extraCssText: "box-shadow: 0 1px 3px rgb(41 43 41 / 0.08);",
  },
};

function axisStyle(showLabels: boolean) {
  return {
    axisLine: { lineStyle: { color: LINE } },
    axisTick: { show: false },
    axisLabel: { show: showLabels, color: SUBTLE, fontSize: 10 },
    splitLine: { lineStyle: { color: LINE, type: "dashed" as const } },
  };
}

/**
 * One indicator over time.
 *
 * Colour carries the direction from the reader's point of view: a rising
 * input price is terracotta because the reader is watching their costs, not
 * their portfolio. That is the same decision the Jinja design system made.
 */
export function IndicatorChart({
  indicator,
  height = 120,
}: {
  indicator: Indicator;
  height?: number;
}) {
  if (!indicator.plottable) {
    return (
      <p className="py-6 text-center text-xs text-ink-subtle">
        One reading so far — not enough for a trend.
      </p>
    );
  }

  const rising = (indicator.change ?? 0) > 0;
  const colour = rising ? TERRACOTTA : OLIVE;

  const option: EChartsOption = {
    ...BASE,
    grid: { left: 2, right: 2, top: 10, bottom: 2, containLabel: true },
    xAxis: {
      type: "category",
      data: indicator.points.map((point) => point.date),
      boundaryGap: false,
      ...axisStyle(false),
      splitLine: { show: false },
    },
    yAxis: {
      type: "value",
      scale: true,
      ...axisStyle(true),
    },
    tooltip: {
      ...BASE.tooltip,
      formatter: (params: unknown) => {
        const points = params as Array<{ axisValue: string; data: number }>;
        const point = points[0];
        return `${shortDate(point.axisValue)}<br/><strong>${point.data}</strong> ${
          indicator.unit ?? ""
        }`;
      },
    },
    series: [
      {
        type: "line",
        data: indicator.points.map((point) => point.value),
        smooth: false,
        symbol: "circle",
        symbolSize: 4,
        lineStyle: { width: 1.75, color: colour },
        itemStyle: { color: colour },
        areaStyle: { color: colour, opacity: 0.07 },
      },
    ],
  };

  return <ReactECharts option={option} style={{ height }} notMerge opts={{ renderer: "svg" }} />;
}

/**
 * Several indicators as percentage change from their first reading.
 *
 * Comparing a cement price in rupees per bag against a rupee-per-dollar rate
 * on one axis is meaningless, so everything is rebased to percentage change.
 * The axis is labelled accordingly — a reader must not mistake this for a
 * price.
 */
export function ComparisonChart({
  indicators,
  height = 240,
}: {
  indicators: Indicator[];
  height?: number;
}) {
  const plottable = indicators.filter((indicator) => indicator.plottable);
  if (plottable.length === 0) return null;

  const dates = Array.from(
    new Set(plottable.flatMap((indicator) => indicator.points.map((p) => p.date)))
  ).sort();

  const palette = [OLIVE, TERRACOTTA, "#c5a35b", "#5d615b"];

  const option: EChartsOption = {
    ...BASE,
    legend: {
      bottom: 0,
      icon: "roundRect",
      itemWidth: 8,
      itemHeight: 8,
      textStyle: { color: MUTED, fontSize: 11 },
    },
    grid: { left: 8, right: 12, top: 12, bottom: 34, containLabel: true },
    xAxis: { type: "category", data: dates, boundaryGap: false, ...axisStyle(true) },
    yAxis: {
      type: "value",
      ...axisStyle(true),
      axisLabel: { color: SUBTLE, fontSize: 10, formatter: "{value}%" },
    },
    tooltip: { ...BASE.tooltip, valueFormatter: (value) => `${Number(value).toFixed(1)}%` },
    series: plottable.map((indicator, index) => {
      const base = indicator.points[0]?.value ?? 0;
      const byDate = new Map(indicator.points.map((p) => [p.date, p.value]));
      return {
        name: indicator.label,
        type: "line" as const,
        connectNulls: false,
        smooth: false,
        symbol: "circle",
        symbolSize: 4,
        lineStyle: { width: 1.75, color: palette[index % palette.length] },
        itemStyle: { color: palette[index % palette.length] },
        data: dates.map((date) => {
          const value = byDate.get(date);
          if (value === undefined || !base) return null;
          return Number((((value - base) / base) * 100).toFixed(2));
        }),
      };
    }),
  };

  return <ReactECharts option={option} style={{ height }} notMerge opts={{ renderer: "svg" }} />;
}

/**
 * Where a business's exposure sits, by topic.
 *
 * Horizontal bars rather than a pie: these are magnitudes to compare, and a
 * pie makes that harder for no benefit.
 */
export function ExposureChart({
  rows,
  height = 200,
}: {
  rows: Array<{ label: string; pct: number }>;
  height?: number;
}) {
  if (rows.length === 0) return null;
  const ordered = [...rows].sort((a, b) => a.pct - b.pct);

  const option: EChartsOption = {
    ...BASE,
    grid: { left: 8, right: 44, top: 8, bottom: 8, containLabel: true },
    xAxis: { type: "value", ...axisStyle(false), splitLine: { show: false } },
    yAxis: {
      type: "category",
      data: ordered.map((row) => row.label),
      ...axisStyle(true),
      splitLine: { show: false },
    },
    tooltip: {
      ...BASE.tooltip,
      trigger: "item",
      formatter: (params: unknown) => {
        const point = params as { name: string; value: number };
        return `${point.name}<br/><strong>${percent(point.value / 100)}</strong> of monthly cost`;
      },
    },
    series: [
      {
        type: "bar",
        data: ordered.map((row) => Number((row.pct * 100).toFixed(3))),
        barMaxWidth: 14,
        itemStyle: { color: TERRACOTTA, borderRadius: [0, 2, 2, 0] },
        label: {
          show: true,
          position: "right",
          // ECharts types this callback loosely; the value is the number put
          // into `data` above, rebased to a percentage.
          formatter: (params: { value?: unknown }) =>
            percent(Number(params.value ?? 0) / 100),
          color: MUTED,
          fontSize: 10,
        },
      },
    ],
  };

  return <ReactECharts option={option} style={{ height }} notMerge opts={{ renderer: "svg" }} />;
}

/**
 * Cost exposure by month, drawn as the band it actually is.
 *
 * Two stacked bars per month: the nearer end of the band solid, the distance
 * to the far end lighter above it. A single bar would have to pick an end —
 * the low one understates and the high one alarms — or split the difference,
 * which would draw a figure nothing computed. The band carries no
 * distribution inside it, so the gap is left looking like what it is: the
 * part we do not know.
 *
 * Months with nothing priced arrive with zeroes rather than dropped, and are
 * drawn as the flat stretch they were. Closing the gap would imply costs
 * moved steadily between two points a quarter apart.
 */
export function MonthlyImpactChart({
  months,
  format,
  height = 200,
}: {
  months: Array<{ month: string; low: number; high: number; changes: number }>;
  format: (value: number) => string;
  height?: number;
}) {
  if (months.length < 2) return null;

  const labels = months.map((row) =>
    new Date(`${row.month}-01T00:00:00Z`).toLocaleDateString("en-GB", {
      month: "short",
      timeZone: "UTC",
    })
  );

  const option: EChartsOption = {
    ...BASE,
    xAxis: { type: "category", data: labels, ...axisStyle(true) },
    yAxis: {
      type: "value",
      ...axisStyle(true),
      axisLabel: {
        color: SUBTLE,
        fontSize: 10,
        formatter: (value: number) => format(value),
      },
    },
    tooltip: {
      ...BASE.tooltip,
      formatter: (params: unknown) => {
        const points = params as Array<{ dataIndex: number }>;
        const row = months[points[0]?.dataIndex ?? 0];
        if (!row) return "";
        if (row.changes === 0) return `${row.month}<br/>nothing priced`;
        const count = `${row.changes} priced change${row.changes === 1 ? "" : "s"}`;
        return `${row.month}<br/><strong>${format(row.low)} – ${format(
          row.high
        )}</strong><br/>${count}`;
      },
    },
    series: [
      {
        type: "bar",
        stack: "band",
        data: months.map((row) => row.low),
        barMaxWidth: 28,
        itemStyle: { color: TERRACOTTA },
      },
      {
        // The width of the uncertainty, not a second quantity. Lighter, and
        // never labelled with a figure of its own.
        type: "bar",
        stack: "band",
        data: months.map((row) => Math.max(row.high - row.low, 0)),
        barMaxWidth: 28,
        itemStyle: { color: TERRACOTTA, opacity: 0.3 },
      },
    ],
  };

  return (
    <ReactECharts option={option} style={{ height }} notMerge opts={{ renderer: "svg" }} />
  );
}

/**
 * One dependency's price over time.
 *
 * Taller than `IndicatorChart` and labelled on both axes, because this is the
 * view a reader opened deliberately rather than a sparkline they glanced at.
 *
 * The caller is responsible for not rendering this when `hasData` is false.
 * A chart component that invents an empty state is a chart component that
 * will one day invent a series, and the whole point of this screen is that
 * it never does.
 */
export function PriceHistoryChart({
  history,
  height = 260,
}: {
  history: DependencyHistory;
  height?: number;
}) {
  const rising = (history.change ?? 0) > 0;
  const colour = rising ? TERRACOTTA : OLIVE;
  const unit = history.unit ?? "";

  const option: EChartsOption = {
    ...BASE,
    grid: { left: 8, right: 16, top: 20, bottom: 8, containLabel: true },
    xAxis: {
      type: "category",
      data: history.points.map((point) => point.date),
      boundaryGap: false,
      ...axisStyle(true),
      splitLine: { show: false },
      axisLabel: {
        color: SUBTLE,
        fontSize: 10,
        formatter: (value: string) => shortDate(value),
      },
    },
    yAxis: { type: "value", scale: true, ...axisStyle(true), name: unit, nameTextStyle: { color: SUBTLE, fontSize: 10, align: "left" } },
    tooltip: {
      ...BASE.tooltip,
      formatter: (params: unknown) => {
        const rows = params as Array<{ dataIndex: number; data: number }>;
        const point = history.points[rows[0]?.dataIndex ?? 0];
        if (!point) return "";
        const corroborated =
          point.corroborations > 1
            ? `<br/><span style="color:${SUBTLE}">${point.corroborations} sources agree</span>`
            : "";
        return [
          `<strong>${point.value.toLocaleString()}</strong> ${unit}`,
          `<span style="color:${MUTED}">${fullDate(point.date)}</span>`,
          `<span style="color:${SUBTLE}">${point.sourceName}</span>${corroborated}`,
        ].join("<br/>");
      },
    },
    series: [
      {
        type: "line",
        data: history.points.map((point) => point.value),
        smooth: false,
        symbol: "circle",
        symbolSize: 6,
        lineStyle: { width: 2, color: colour },
        itemStyle: { color: colour },
        areaStyle: { color: colour, opacity: 0.07 },
      },
    ],
  };

  return <ReactECharts option={option} style={{ height }} notMerge opts={{ renderer: "svg" }} />;
}

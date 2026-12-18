"use client";

import type { EChartsOption } from "echarts";
import dynamic from "next/dynamic";

// Loaded when the first chart renders, not with every page: echarts is the
// largest thing in the bundle by a distance, and the feed, the settings and
// the onboarding never draw one.
const LazyECharts = dynamic(() => import("echarts-for-react"), {
  ssr: false,
  loading: () => <div className="h-full w-full animate-pulse rounded-control bg-border/60" />,
});

/**
 * The chart in a box of its final height. The library loads on first use,
 * and its placeholder used to be a short grey bar that the chart then
 * pushed aside: a layout shift three seconds into every page with a
 * chart. The box takes the height the chart will have, so the placeholder
 * and the chart occupy the same space.
 */
function ReactECharts(props: React.ComponentProps<typeof LazyECharts>) {
  const height = props.style?.height ?? 160;
  return (
    <div style={{ height }} className="w-full">
      <LazyECharts {...props} style={{ ...props.style, height: "100%" }} />
    </div>
  );
}

import { axisStyle, chartBase, useChartPalette } from "@/lib/chart-theme";
import { fullDate, percent, shortDate, label as labelOf } from "@/lib/format";
import type { TopicRow } from "@/lib/topics";
import type { DependencyHistory, Indicator, SocialPost } from "@/lib/types";

/**
 * Charts.
 *
 * Two rules, both inherited from the backend and neither negotiable:
 *
 *   **Nothing is drawn that was not measured.** Every point comes from
 *   `extracted_facts` — a figure printed in an article and checked against
 *   its text before it was stored — or from a row the pipeline wrote. There
 *   is no interpolation, no smoothing between known values and no synthetic
 *   series. A gap in a line is a week nobody published a figure, and it
 *   should look like one.
 *
 *   **A series with fewer than two points is not drawn.** One figure is a
 *   dot; rendering it as a flat line asserts a stability the data does not
 *   show. The backend already marks these `plottable: false` and the caller
 *   shows a note instead.
 *
 * The theme is set here rather than per chart so every chart in the product
 * shares one visual language: the page's own ground, hairline axes, one
 * accent that means something. ECharts paints with literal colours, so the
 * palette is read out of the stylesheet's variables at render time and read
 * again when the theme changes — the chart cannot inherit a CSS variable the
 * way a `<div>` can.
 */

/**
 * Text going into a tooltip. ECharts renders a formatter's string as HTML,
 * and the headlines, labels and units here come from pages we scraped and
 * from model output. Escaped, a headline with a tag in it is a headline
 * with a tag in it; unescaped, it runs when the reader hovers.
 */
function esc(value: unknown): string {
  return String(value ?? "").replace(/[&<>"']/g, (c) =>
    c === "&" ? "&amp;" : c === "<" ? "&lt;" : c === ">" ? "&gt;" : c === '"' ? "&quot;" : "&#39;"
  );
}

const RENDER = { renderer: "svg" as const };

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
  const palette = useChartPalette();

  if (!indicator.plottable) {
    return (
      <p className="py-6 text-center text-small text-text-subtle">
        One reading so far — not enough for a trend.
      </p>
    );
  }

  const rising = (indicator.change ?? 0) > 0;
  const colour = rising ? palette.negative : palette.positive;
  const BASE = chartBase(palette);

  const option: EChartsOption = {
    ...BASE,
    grid: { left: 2, right: 2, top: 10, bottom: 2, containLabel: true },
    xAxis: {
      type: "category",
      data: indicator.points.map((point) => point.date),
      boundaryGap: false,
      ...axisStyle(palette, false),
      splitLine: { show: false },
    },
    yAxis: {
      type: "value",
      scale: true,
      ...axisStyle(palette, true),
    },
    tooltip: {
      ...BASE.tooltip,
      formatter: (params: unknown) => {
        const points = params as Array<{ axisValue: string; data: number }>;
        const point = points[0];
        return `${shortDate(point.axisValue)}<br/><strong>${point.data}</strong> ${esc(indicator.unit ?? "")}`;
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

  return <ReactECharts option={option} style={{ height }} notMerge opts={RENDER} />;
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
  const palette = useChartPalette();
  const plottable = indicators.filter((indicator) => indicator.plottable);
  if (plottable.length === 0) return null;

  const dates = Array.from(
    new Set(plottable.flatMap((indicator) => indicator.points.map((p) => p.date)))
  ).sort();

  const colours = [palette.positive, palette.negative, palette.attention, palette.muted];
  const BASE = chartBase(palette);

  const option: EChartsOption = {
    ...BASE,
    legend: {
      bottom: 0,
      icon: "roundRect",
      itemWidth: 8,
      itemHeight: 8,
      textStyle: { color: palette.muted, fontSize: 11 },
    },
    grid: { left: 8, right: 12, top: 12, bottom: 34, containLabel: true },
    xAxis: {
      type: "category",
      data: dates,
      boundaryGap: false,
      ...axisStyle(palette, true),
    },
    yAxis: {
      type: "value",
      ...axisStyle(palette, true),
      axisLabel: { color: palette.subtle, fontSize: 10, formatter: "{value}%" },
    },
    tooltip: { ...BASE.tooltip, valueFormatter: (value) => `${Number(value).toFixed(1)}%` },
    series: plottable.map((indicator, index) => {
      const first = indicator.points[0]?.value ?? 0;
      const byDate = new Map(indicator.points.map((p) => [p.date, p.value]));
      return {
        name: indicator.label,
        type: "line" as const,
        connectNulls: false,
        smooth: false,
        symbol: "circle",
        symbolSize: 4,
        lineStyle: { width: 1.75, color: colours[index % colours.length] },
        itemStyle: { color: colours[index % colours.length] },
        data: dates.map((date) => {
          const value = byDate.get(date);
          if (value === undefined || !first) return null;
          return Number((((value - first) / first) * 100).toFixed(2));
        }),
      };
    }),
  };

  return <ReactECharts option={option} style={{ height }} notMerge opts={RENDER} />;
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
  const palette = useChartPalette();
  if (rows.length === 0) return null;
  const ordered = [...rows].sort((a, b) => a.pct - b.pct);
  const BASE = chartBase(palette);

  const option: EChartsOption = {
    ...BASE,
    grid: { left: 8, right: 44, top: 8, bottom: 8, containLabel: true },
    xAxis: { type: "value", ...axisStyle(palette, false), splitLine: { show: false } },
    yAxis: {
      type: "category",
      data: ordered.map((row) => row.label),
      ...axisStyle(palette, true),
      splitLine: { show: false },
    },
    tooltip: {
      ...BASE.tooltip,
      trigger: "item",
      formatter: (params: unknown) => {
        const point = params as { name: string; value: number };
        return `${esc(point.name)}<br/><strong>${percent(point.value / 100)}</strong> of monthly cost`;
      },
    },
    series: [
      {
        type: "bar",
        data: ordered.map((row) => Number((row.pct * 100).toFixed(3))),
        barMaxWidth: 14,
        itemStyle: { color: palette.negative, borderRadius: [0, 2, 2, 0] },
        label: {
          show: true,
          position: "right",
          formatter: (params: { value?: unknown }) =>
            percent(Number(params.value ?? 0) / 100),
          color: palette.muted,
          fontSize: 10,
        },
      },
    ],
  };

  return <ReactECharts option={option} style={{ height }} notMerge opts={RENDER} />;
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
  const palette = useChartPalette();
  if (months.length < 2) return null;

  const labels = months.map((row) =>
    new Date(`${row.month}-01T00:00:00Z`).toLocaleDateString("en-GB", {
      month: "short",
      timeZone: "UTC",
    })
  );
  const BASE = chartBase(palette);

  const option: EChartsOption = {
    ...BASE,
    xAxis: { type: "category", data: labels, ...axisStyle(palette, true) },
    yAxis: {
      type: "value",
      ...axisStyle(palette, true),
      axisLabel: {
        color: palette.subtle,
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
        if (row.changes === 0) return `${esc(row.month)}<br/>nothing priced`;
        const count = `${row.changes} priced change${row.changes === 1 ? "" : "s"}`;
        return `${esc(row.month)}<br/><strong>${format(row.low)} – ${format(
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
        itemStyle: { color: palette.negative },
      },
      {
        // The width of the uncertainty, not a second quantity. Lighter, and
        // never labelled with a figure of its own.
        type: "bar",
        stack: "band",
        data: months.map((row) => Math.max(row.high - row.low, 0)),
        barMaxWidth: 28,
        itemStyle: { color: palette.negative, opacity: 0.3 },
      },
    ],
  };

  return <ReactECharts option={option} style={{ height }} notMerge opts={RENDER} />;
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
/**
 * A commodity's readings as one small line, for a tile.
 *
 * Inline SVG rather than a chart instance: a page of twelve tiles should
 * not boot twelve chart engines to draw twelve polylines. The same rules
 * as the full chart: only printed readings, nothing interpolated, drawn
 * only from two or more dated points, and coloured by the direction of
 * the move so a glance says up or down before a number is read.
 */
export function SparkChart({
  points,
  rising,
  height = 36,
  tone = "cost",
  unit,
  label: name,
}: {
  points: Array<{ date: string; value: number; source?: string | null }>;
  rising: boolean;
  height?: number;
  /**
   * "cost": a price the reader pays, so up is drawn as a cost and down as
   * in their favour. "neutral": a count or anything without a side, drawn
   * in the neutral chart colour whichever way it moves.
   */
  tone?: "cost" | "neutral";
  unit?: string;
  /** What the line is of, for the accessible name. */
  label?: string;
}) {
  const palette = useChartPalette();
  const dated = points.filter((point) => point.date && Number.isFinite(point.value));
  if (dated.length < 2) return null;

  const width = 120;
  const pad = 2;
  const values = dated.map((point) => point.value);
  const low = Math.min(...values);
  const high = Math.max(...values);
  const span = high - low || 1;
  const step = (width - pad * 2) / (dated.length - 1);
  const path = dated
    .map((point, index) => {
      const x = pad + index * step;
      const y = height - pad - ((point.value - low) / span) * (height - pad * 2);
      return `${index === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
  const colour = tone === "neutral" ? palette.neutral : rising ? palette.negative : palette.positive;
  const last = dated[dated.length - 1];
  const lastX = pad + (dated.length - 1) * step;
  const lastY = height - pad - ((last.value - low) / span) * (height - pad * 2);
  const first = dated[0];
  const what = name ? `${name}: ` : "";
  const summary = `${what}${dated.length} readings from ${shortDate(first.date)} to ${shortDate(last.date)}, ${
    last.value > first.value ? "up" : last.value < first.value ? "down" : "flat"
  }, latest ${last.value.toLocaleString()}${unit ? ` ${unit}` : ""}`;

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      width="100%"
      height={height}
      preserveAspectRatio="none"
      role="img"
      aria-label={summary}
      className="mt-2 block overflow-visible"
    >
      <path d={path} fill="none" stroke={colour} strokeWidth={1.5} vectorEffect="non-scaling-stroke" />
      <circle cx={lastX} cy={lastY} r={2} fill={colour} />
      {/* One hover target per reading: the value, the date and the source,
          as the browser's own tooltip. Invisible until hovered; the
          accessible summary above is what a screen reader gets. */}
      {dated.map((point, index) => {
        const x = pad + index * step;
        const y = height - pad - ((point.value - low) / span) * (height - pad * 2);
        return (
          <circle key={`${point.date}-${index}`} cx={x} cy={y} r={4} fill="transparent" aria-hidden="true">
            <title>
              {`${point.value.toLocaleString()}${unit ? ` ${unit}` : ""} · ${fullDate(point.date)}${
                point.source ? ` · ${point.source}` : ""
              }`}
            </title>
          </circle>
        );
      })}
    </svg>
  );
}

/**
 * Which way a figure moved against the period before, as an arrow and a
 * few words. Neutral by default; `cost` colours a rise as a cost and a
 * fall as in the reader's favour, which is only true of a price they pay.
 * Says nothing when there is no earlier figure to compare with.
 */
export function TrendArrow({
  current,
  previous,
  tone = "neutral",
  period = "last week",
}: {
  current: number;
  previous: number | null | undefined;
  tone?: "cost" | "neutral";
  period?: string;
}) {
  if (previous === null || previous === undefined) return null;
  const diff = current - previous;
  const direction = diff > 0 ? "up" : diff < 0 ? "down" : "flat";
  const colour =
    tone === "cost" && direction === "up"
      ? "text-negative-text"
      : tone === "cost" && direction === "down"
        ? "text-positive-text"
        : "text-text-subtle";
  const glyph = direction === "up" ? "↑" : direction === "down" ? "↓" : "→";
  const words =
    direction === "flat"
      ? `same as ${period}`
      : `${Math.abs(diff).toLocaleString()} ${direction === "up" ? "more" : "fewer"} than ${period}`;
  return (
    <span className={`inline-flex items-center gap-1 text-small ${colour}`}>
      <span aria-hidden="true">{glyph}</span>
      <span>{words}</span>
    </span>
  );
}

export function PriceHistoryChart({
  history,
  height = 260,
}: {
  history: DependencyHistory;
  height?: number;
}) {
  const palette = useChartPalette();
  const rising = (history.change ?? 0) > 0;
  const colour = rising ? palette.negative : palette.positive;
  const unit = history.unit ?? "";
  const BASE = chartBase(palette);

  const option: EChartsOption = {
    ...BASE,
    grid: { left: 8, right: 16, top: 20, bottom: 8, containLabel: true },
    xAxis: {
      type: "category",
      data: history.points.map((point) => point.date),
      boundaryGap: false,
      ...axisStyle(palette, true),
      splitLine: { show: false },
      axisLabel: {
        color: palette.subtle,
        fontSize: 10,
        formatter: (value: string) => shortDate(value),
      },
    },
    yAxis: {
      type: "value",
      scale: true,
      ...axisStyle(palette, true),
      name: unit,
      nameTextStyle: { color: palette.subtle, fontSize: 10, align: "left" },
    },
    tooltip: {
      ...BASE.tooltip,
      formatter: (params: unknown) => {
        const rows = params as Array<{ dataIndex: number; data: number }>;
        const point = history.points[rows[0]?.dataIndex ?? 0];
        if (!point) return "";
        const corroborated =
          point.corroborations > 1
            ? `<br/><span style="color:${palette.subtle}">${point.corroborations} sources agree</span>`
            : "";
        return [
          `<strong>${point.value.toLocaleString()}</strong> ${esc(unit)}`,
          `<span style="color:${palette.muted}">${fullDate(point.date)}</span>`,
          `<span style="color:${palette.subtle}">${esc(point.sourceName)}</span>${corroborated}`,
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

  return <ReactECharts option={option} style={{ height }} notMerge opts={RENDER} />;
}

/* ------------------------------------------------------------------------ */

/**
 * What reached the reader, by topic.
 *
 * Counts, deliberately: a count is a thing nobody can dispute. The urgent
 * part of each bar is drawn solid and the rest lighter, so a topic with
 * many quiet items and one that is all alarms read differently at a glance.
 *
 * Each bar is a filter. Clicking it opens the feed on that topic, which is
 * the one thing a reader looking at this breakdown wants to do next.
 */
export function TopicBreakdownChart({
  rows,
  onSelect,
}: {
  rows: TopicRow[];
  onSelect?: (topic: string) => void;
}) {
  const palette = useChartPalette();
  if (rows.length === 0) return null;

  const ordered = [...rows].sort((a, b) => a.count - b.count);
  const height = Math.max(96, ordered.length * 26 + 16);
  const BASE = chartBase(palette);

  const option: EChartsOption = {
    ...BASE,
    grid: { left: 4, right: 32, top: 4, bottom: 4, containLabel: true },
    xAxis: {
      type: "value",
      minInterval: 1,
      ...axisStyle(palette, false),
      splitLine: { show: false },
    },
    yAxis: {
      type: "category",
      data: ordered.map((row) => row.label),
      ...axisStyle(palette, true),
      axisLabel: { color: palette.muted, fontSize: 11, fontFamily: palette.font, width: 150, overflow: "truncate" },
      axisLine: { show: false },
      splitLine: { show: false },
    },
    tooltip: {
      ...BASE.tooltip,
      formatter: (params: unknown) => {
        const points = params as Array<{ dataIndex: number }>;
        const row = ordered[points[0]?.dataIndex ?? 0];
        if (!row) return "";
        const urgent = row.urgent > 0 ? `<br/>${row.urgent} urgent` : "";
        return `${esc(row.label)}<br/><strong>${row.count}</strong> item${
          row.count === 1 ? "" : "s"
        }${urgent}${onSelect ? `<br/><span style="color:${palette.subtle}">click to open in the feed</span>` : ""}`;
      },
    },
    series: [
      {
        type: "bar",
        stack: "topic",
        data: ordered.map((row) => row.urgent),
        barMaxWidth: 12,
        cursor: onSelect ? "pointer" : "default",
        itemStyle: { color: palette.negative },
      },
      {
        type: "bar",
        stack: "topic",
        data: ordered.map((row) => row.count - row.urgent),
        barMaxWidth: 12,
        cursor: onSelect ? "pointer" : "default",
        itemStyle: { color: palette.muted, opacity: 0.55, borderRadius: [0, 2, 2, 0] },
        label: {
          show: true,
          position: "right",
          color: palette.subtle,
          fontSize: 10,
          formatter: (params: { dataIndex?: number }) =>
            String(ordered[params.dataIndex ?? 0]?.count ?? ""),
        },
      },
    ],
  };

  return (
    <ReactECharts
      option={option}
      style={{ height }}
      notMerge
      opts={RENDER}
      onEvents={
        onSelect
          ? {
              click: (params: { dataIndex?: number }) => {
                const row = ordered[params.dataIndex ?? -1];
                if (row) onSelect(row.topic);
              },
            }
          : undefined
      }
    />
  );
}

/* ------------------------------------------------------------------------ */

export interface ActivityMark {
  id: number;
  company: string;
  /** ISO date. Marks with no date are not drawn: there is nowhere to put them. */
  date: string;
  kind: string;
  headline: string;
  /** `assessed` is our reading rather than a quote, and is drawn hollow. */
  verification: string;
}

/**
 * What each watched company has been doing, laid out in time.
 *
 * One row per company, one mark per development, placed where it happened.
 * This is the view the table cannot give: whether a rival's six developments
 * were spread across a quarter or all landed last week, and whether two
 * companies moved at the same moment.
 *
 * A quoted development is a filled mark; an assessed one — our reading of an
 * article rather than something it said — is hollow, which is the same
 * distinction the list underneath makes with a label. Nothing is drawn that
 * has no date, because a mark placed arbitrarily is a claim about when.
 */
export function ActivityStripChart({
  companies,
  marks,
  onSelect,
}: {
  companies: string[];
  marks: ActivityMark[];
  onSelect?: (id: number) => void;
}) {
  const palette = useChartPalette();
  const dated = marks.filter((mark) => mark.date && !Number.isNaN(Date.parse(mark.date)));
  if (companies.length === 0 || dated.length === 0) return null;

  const height = Math.max(120, companies.length * 34 + 40);
  // The row names are drawn at values the axis did not generate ticks for,
  // and ECharts does not measure those when it sizes the grid. The margin
  // is set from the longest name instead, capped so one long name cannot
  // push the chart off the card.
  const longest = Math.max(...companies.map((name) => name.length));
  const labelWidth = Math.min(180, Math.round(longest * 6.4) + 16);
  const BASE = chartBase(palette);
  const quoted = dated.filter((mark) => mark.verification !== "assessed");
  const assessed = dated.filter((mark) => mark.verification === "assessed");

  // Two developments for one company on one day would sit on the same
  // pixel and read as one. They are spread a little within the company's
  // row -- up and down, never sideways, so nothing moves in time. The row
  // index is the y value, which is why the axis is numeric and labelled
  // with names rather than a category axis.
  const rowOf = new Map(companies.map((name, index) => [name, index]));
  const onDay = new Map<string, number>();
  for (const mark of dated) {
    const key = `${mark.company}|${mark.date.slice(0, 10)}`;
    onDay.set(key, (onDay.get(key) ?? 0) + 1);
  }
  const placed = new Map<string, number>();
  const toPoint = (mark: ActivityMark) => {
    const key = `${mark.company}|${mark.date.slice(0, 10)}`;
    const total = onDay.get(key) ?? 1;
    const index = placed.get(key) ?? 0;
    placed.set(key, index + 1);
    const offset = total === 1 ? 0 : (index - (total - 1) / 2) * 0.42;
    return {
      value: [Date.parse(mark.date), (rowOf.get(mark.company) ?? 0) + offset],
      id: mark.id,
      headline: mark.headline,
      kind: mark.kind,
      date: mark.date,
    };
  };

  const DAY = 24 * 60 * 60 * 1000;
  const times = dated.map((mark) => Date.parse(mark.date));
  const earliest = Math.min(...times);
  const latest = Math.max(...times);
  // A couple of days either side, so a mark is never on the frame, and at
  // least a week in view so two marks a day apart are not stretched across
  // the whole width as if they were a quarter apart.
  const span = Math.max(latest - earliest, 7 * DAY);
  const pad = Math.max(2 * DAY, span * 0.08);

  const option: EChartsOption = {
    ...BASE,
    grid: { left: labelWidth, right: 16, top: 8, bottom: 24 },
    xAxis: {
      type: "time",
      min: earliest - pad,
      max: Math.max(latest, earliest + 7 * DAY) + pad,
      minInterval: DAY,
      ...axisStyle(palette, true),
      splitLine: { show: true, lineStyle: { color: palette.border, type: "dashed" } },
      axisLabel: {
        color: palette.subtle,
        fontSize: 10,
        hideOverlap: true,
        formatter: (value: number) => shortDate(new Date(value).toISOString()),
      },
    },
    yAxis: {
      type: "value",
      // Half a unit beyond each end, so the ticks -- and the split lines
      // that follow them -- fall between rows, and the names sit on the
      // rows themselves.
      min: -0.5,
      max: companies.length - 0.5,
      interval: 1,
      inverse: true,
      ...axisStyle(palette, true),
      axisLabel: {
        color: palette.muted,
        fontSize: 11,
        width: labelWidth - 12,
        overflow: "truncate",
        customValues: companies.map((_, index) => index),
        formatter: (value: number) => companies[value] ?? "",
      },
      axisLine: { show: false },
      splitLine: { show: true, lineStyle: { color: palette.border } },
    },
    tooltip: {
      ...BASE.tooltip,
      trigger: "item",
      formatter: (params: unknown) => {
        const point = params as {
          data: { headline: string; kind: string; date: string };
          seriesName: string;
        };
        const label =
          point.seriesName === "assessed"
            ? `<span style="color:${palette.subtle}">our reading, not a quote</span><br/>`
            : "";
        return `${esc(label)}<strong>${esc(labelOf(point.data.kind))}</strong> · ${fullDate(
          point.data.date
        )}<br/>${esc(point.data.headline)}${
          onSelect ? `<br/><span style="color:${palette.subtle}">click to open the article</span>` : ""
        }`;
      },
    },
    series: [
      {
        name: "reported",
        type: "scatter",
        data: quoted.map(toPoint),
        symbolSize: 10,
        cursor: onSelect ? "pointer" : "default",
        itemStyle: { color: palette.text, opacity: 0.85 },
        emphasis: { scale: 1.4 },
      },
      {
        name: "assessed",
        type: "scatter",
        data: assessed.map(toPoint),
        symbolSize: 10,
        cursor: onSelect ? "pointer" : "default",
        itemStyle: {
          color: palette.surface,
          borderColor: palette.attention,
          borderWidth: 1.5,
        },
        emphasis: { scale: 1.4 },
      },
    ],
  };

  return (
    <ReactECharts
      option={option}
      style={{ height }}
      notMerge
      opts={RENDER}
      onEvents={
        onSelect
          ? {
              click: (params: { data?: { id?: number } }) => {
                if (params.data?.id !== undefined) onSelect(params.data.id);
              },
            }
          : undefined
      }
    />
  );
}

/* ------------------------------------------------------------------------ */

export interface BandRow {
  label: string;
  /** Both ends, as positive magnitudes. The caller says which way they point. */
  low: number;
  high: number;
  count: number;
}

/**
 * Cost or saving by topic, each drawn as the band it is.
 *
 * A floating bar from the nearer end to the further end. The gap before it
 * is the part of the axis the figure never reaches; the bar is the range it
 * might. The same rule as the monthly chart — no midpoint, no single
 * figure — applied across topics instead of across time, so a reader can
 * see which kind of change is doing the damage.
 */
export function BandByTopicChart({
  rows,
  format,
  tone,
}: {
  rows: BandRow[];
  format: (value: number) => string;
  tone: "cost" | "saving";
}) {
  const palette = useChartPalette();
  if (rows.length === 0) return null;

  const ordered = [...rows].sort((a, b) => a.high - b.high);
  const colour = tone === "cost" ? palette.negative : palette.positive;
  const height = Math.max(90, ordered.length * 30 + 16);
  const BASE = chartBase(palette);

  const option: EChartsOption = {
    ...BASE,
    grid: { left: 4, right: 12, top: 4, bottom: 4, containLabel: true },
    xAxis: {
      type: "value",
      ...axisStyle(palette, true),
      axisLabel: {
        color: palette.subtle,
        fontSize: 10,
        formatter: (value: number) => format(value),
      },
    },
    yAxis: {
      type: "category",
      data: ordered.map((row) => row.label),
      ...axisStyle(palette, true),
      axisLabel: { color: palette.muted, fontSize: 11, fontFamily: palette.font, width: 150, overflow: "truncate" },
      axisLine: { show: false },
      splitLine: { show: false },
    },
    tooltip: {
      ...BASE.tooltip,
      formatter: (params: unknown) => {
        const points = params as Array<{ dataIndex: number }>;
        const row = ordered[points[0]?.dataIndex ?? 0];
        if (!row) return "";
        return `${esc(row.label)}<br/><strong>${format(row.low)} – ${format(row.high)}</strong> a month<br/>${
          row.count
        } change${row.count === 1 ? "" : "s"}`;
      },
    },
    series: [
      {
        // The invisible run-up to the nearer end. Not a quantity.
        type: "bar",
        stack: "band",
        data: ordered.map((row) => row.low),
        barMaxWidth: 12,
        itemStyle: { color: "transparent" },
        emphasis: { disabled: true },
        silent: true,
      },
      {
        type: "bar",
        stack: "band",
        data: ordered.map((row) => Math.max(row.high - row.low, 0)),
        barMaxWidth: 12,
        itemStyle: { color: colour, borderRadius: 2 },
      },
    ],
  };

  return <ReactECharts option={option} style={{ height }} notMerge opts={RENDER} />;
}

/* ------------------------------------------------------------------------ */

/**
 * How far each of a competitor's recent posts travelled.
 *
 * One bar per post that carries a view count, in the order they were
 * published. Posts the platform gave no count for are left out rather than
 * drawn at zero — null is not zero, and a row of zeroes would say their
 * channel is dead when what is true is that we were not told.
 *
 * Needs two counted posts to draw. One bar is a number; the panel already
 * prints that.
 */
export function PostReachChart({ posts }: { posts: SocialPost[] }) {
  const palette = useChartPalette();
  const counted = posts
    .filter((post) => post.viewCount !== null && post.publishedAt)
    .sort((a, b) => Date.parse(a.publishedAt!) - Date.parse(b.publishedAt!));
  if (counted.length < 2) return null;

  const BASE = chartBase(palette);
  const option: EChartsOption = {
    ...BASE,
    grid: { left: 4, right: 8, top: 8, bottom: 4, containLabel: true },
    xAxis: {
      type: "category",
      data: counted.map((post) => shortDate(post.publishedAt)),
      ...axisStyle(palette, true),
      splitLine: { show: false },
    },
    yAxis: {
      type: "value",
      ...axisStyle(palette, true),
      axisLabel: {
        color: palette.subtle,
        fontSize: 10,
        formatter: (value: number) => compact(value),
      },
    },
    tooltip: {
      ...BASE.tooltip,
      formatter: (params: unknown) => {
        const points = params as Array<{ dataIndex: number }>;
        const post = counted[points[0]?.dataIndex ?? 0];
        if (!post) return "";
        return `<strong>${post.viewCount!.toLocaleString()}</strong> views<br/><span style="color:${
          palette.muted
        }">${esc(post.title ?? post.url)}</span><br/><span style="color:${palette.subtle}">${fullDate(
          post.publishedAt
        )}</span>`;
      },
    },
    series: [
      {
        type: "bar",
        data: counted.map((post) => post.viewCount),
        barMaxWidth: 18,
        cursor: "pointer",
        itemStyle: { color: palette.muted, opacity: 0.7, borderRadius: [2, 2, 0, 0] },
      },
    ],
  };

  return (
    <ReactECharts
      option={option}
      style={{ height: 140 }}
      notMerge
      opts={RENDER}
      onEvents={{
        click: (params: { dataIndex?: number }) => {
          const post = counted[params.dataIndex ?? -1];
          if (post) window.open(post.url, "_blank", "noopener,noreferrer");
        },
      }}
    />
  );
}

function compact(value: number): string {
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}m`;
  if (value >= 1_000) return `${Math.round(value / 1_000)}k`;
  return String(value);
}

export { useChartPalette };

"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { PriceHistoryChart, SparkChart } from "@/components/charts";
import {
  Button,
  Card,
  CardBody,
  CardHeader,
  Chip,
  Empty,
  PageHeader,
  Segmented,
  Skeleton,
} from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { fullDate, percent, titleCase } from "@/lib/format";
import type { DependencyHistory, FactCommodity, FactRow } from "@/lib/types";

const PAGE = 50;

const WINDOW_LABELS: Record<number, string> = {
  30: "30 days",
  90: "3 months",
  180: "6 months",
  365: "1 year",
};

/**
 * Facts & Insights.
 *
 * The facts are every figure our sources printed, each with the sentence it
 * was read from and the article it came from. The insights are arithmetic
 * over those figures and nothing more: how many times the press printed a
 * number for a commodity, the latest one, and how far it moved from the
 * first reading in the window. No model writes anything on this page.
 *
 * The same ledger for everyone, which is what makes it checkable. The
 * dependencies page is the per-reader view of the same rows.
 *
 * Filters live in the URL, as on the feed, so a commodity's page is a link.
 */
function FactsPage() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();

  const commodity = params.get("commodity") || undefined;
  const days = Number(params.get("days") ?? "90") || 90;
  const page = Math.max(1, Number(params.get("page") ?? "1") || 1);

  const { data, isLoading, error } = useQuery({
    queryKey: ["facts", commodity, days, page],
    queryFn: () => api.facts({ commodity, days, offset: (page - 1) * PAGE, limit: PAGE }),
  });

  function update(patch: Record<string, string | number | undefined>) {
    const next = new URLSearchParams(params.toString());
    for (const [key, value] of Object.entries(patch)) {
      if (value === undefined || value === "") next.delete(key);
      else next.set(key, String(value));
    }
    if (!("page" in patch)) next.delete("page");
    const query = next.toString();
    router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
  }

  if (isLoading) return <Skeleton className="h-96" />;
  if (error || !data) {
    return <Empty title="Could not load the figures." hint={(error as Error | null)?.message} />;
  }

  const selected = data.commodities.find((item) => item.commodity === commodity) ?? null;
  const moved = data.commodities
    .filter((item) => item.change !== null)
    .sort((a, b) => Math.abs(b.change!) - Math.abs(a.change!))
    .slice(0, 6);

  return (
    <div className="space-y-5">
      <PageHeader
        title="Prices"
        lede="Every figure the press printed, with the sentence it came from."
        action={
          <Segmented
            label="Period"
            options={(data.windowChoices.length ? data.windowChoices : [90]).map((choice) => ({
              value: choice,
              label: WINDOW_LABELS[choice] ?? `${choice} days`,
            }))}
            value={data.windowDays}
            onChange={(value) => update({ days: value })}
          />
        }
      />

      {data.commodities.length === 0 && data.items.length === 0 ? (
        <Empty
          title="No figures in this period."
          hint="A figure appears here once an article prints one and it checks out against the text. A longer period may hold some."
        />
      ) : (
        <>
          {/* --------------------------------------------- what moved most */}
          {moved.length > 0 && (
            <Card>
              <CardHeader
                title="What moved"
                help="First printed reading in the period against the latest. A commodity with one reading is not here: one figure is not a move."
              />
              <CardBody className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                {moved.map((item) => (
                  <button
                    key={item.commodity}
                    type="button"
                    onClick={() => update({ commodity: item.commodity })}
                    className={cn(
                      "rounded-control border px-3 py-2 text-left transition-colors",
                      item.commodity === commodity
                        ? "border-positive bg-positive-soft"
                        : "border-border hover:border-border-control"
                    )}
                  >
                    <div className="flex items-baseline justify-between gap-2">
                      <span className="text-body font-medium">{titleCase(item.commodity)}</span>
                      <span
                        className={cn(
                          "tabular text-body font-semibold",
                          item.change! > 0
                            ? "text-negative-text"
                            : item.change! < 0
                              ? "text-positive-text"
                              : "text-text-subtle"
                        )}
                      >
                        {item.change === 0 ? "unchanged" : percent(item.change, true)}
                      </span>
                    </div>
                    <p className="tabular mt-0.5 text-small text-text-subtle">
                      {item.latestValue?.toLocaleString()}{" "}
                      {unitLabel(item.unit)} · {item.count} reading{item.count === 1 ? "" : "s"}
                    </p>
                    {/* The move, drawn: every tile carries its own line, so
                        the page shows prices going up or down at a glance
                        rather than one chart for whichever tile was clicked. */}
                    {item.plottable && (
                      <SparkChart
                        points={item.readings.map((reading) => ({ date: reading.date, value: reading.value }))}
                        rising={(item.change ?? 0) > 0}
                      />
                    )}
                  </button>
                ))}
              </CardBody>
            </Card>
          )}

          {/* ------------------------------------------------ commodities */}
          <div className="flex flex-wrap items-center gap-1.5">
            <FilterChip on={!commodity} onClick={() => update({ commodity: undefined })}>
              Everything · {data.commodities.reduce((sum, item) => sum + item.count, 0)}
            </FilterChip>
            {data.commodities.map((item) => (
              <FilterChip
                key={item.commodity}
                on={item.commodity === commodity}
                onClick={() => update({ commodity: item.commodity })}
              >
                {titleCase(item.commodity)} · {item.count}
              </FilterChip>
            ))}
          </div>

          {/* ------------------------------------------------- the line */}
          {selected && (
            <Card>
              <CardHeader
                title={`${titleCase(selected.commodity)}, as printed`}
                hint={
                  selected.plottable
                    ? "Each point is a figure an article printed. Gaps are weeks nobody printed one; nothing is drawn between."
                    : "One reading so far. A line needs two, and drawing one from a single figure would claim a stability nobody measured."
                }
              />
              <CardBody className="py-2">
                {selected.plottable ? (
                  <PriceHistoryChart history={asHistory(selected)} />
                ) : (
                  <p className="tabular py-4 text-center text-body text-text-muted">
                    {selected.latestValue?.toLocaleString()} {unitLabel(selected.unit)}
                    <span className="text-text-subtle"> on {fullDate(selected.latestDate)}</span>
                  </p>
                )}
              </CardBody>
            </Card>
          )}

          {/* ------------------------------------------------- the ledger */}
          <Card>
            <CardHeader
              title={commodity ? `${titleCase(commodity)} figures` : "Every figure"}
              help="Newest first. The quote is the sentence the figure was read from; the link is the article."
            />
            <CardBody className="p-0">
              {data.items.length === 0 ? (
                <p className="px-4 py-6 text-center text-body text-text-muted">
                  Nothing printed for this in the period.
                </p>
              ) : (
                <ul className="divide-y divide-border">
                  {data.items.map((row) => (
                    <FactLine key={row.id} row={row} />
                  ))}
                </ul>
              )}
            </CardBody>
          </Card>

          {data.total > PAGE && (
            <div className="flex items-center justify-between text-body">
              <Button
                variant="secondary"
                disabled={page <= 1}
                onClick={() => update({ page: page - 1 > 1 ? page - 1 : undefined })}
              >
                Newer
              </Button>
              <span className="tabular text-small text-text-subtle">
                {data.offset + 1}–{Math.min(data.offset + data.limit, data.total)} of {data.total}
              </span>
              <Button
                variant="secondary"
                disabled={data.offset + data.limit >= data.total}
                onClick={() => update({ page: page + 1 })}
              >
                Older
              </Button>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function FactLine({ row }: { row: FactRow }) {
  const hasMove = row.previousValue !== null && row.newValue !== null;
  return (
    <li className="px-4 py-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-body font-medium">
            {row.commodity ? titleCase(row.commodity) : "Figure"}
          </span>
          {row.direction && row.direction !== "unchanged" && (
            <Chip tone={row.direction === "up" ? "cost" : "saving"}>{row.direction}</Chip>
          )}
          {row.direction === "unchanged" && <Chip>unchanged</Chip>}
        </div>
        <span className="tabular text-body">
          {hasMove ? (
            <>
              <span className="text-text-subtle">{row.previousValue!.toLocaleString()} → </span>
              <strong>{row.newValue!.toLocaleString()}</strong>
            </>
          ) : row.newValue !== null ? (
            <strong>{row.newValue.toLocaleString()}</strong>
          ) : row.magnitude !== null ? (
            <strong>{row.magnitude.toLocaleString()}</strong>
          ) : (
            <span className="text-text-subtle">no figure</span>
          )}
          {row.unit && <span className="ml-1 text-small text-text-subtle">{unitLabel(row.unit)}</span>}
        </span>
      </div>
      {row.evidence && (
        <blockquote className="mt-1 border-l-2 border-border pl-3 text-small text-text-muted italic">
          “{row.evidence}”
        </blockquote>
      )}
      <p className="mt-1 text-min text-text-subtle">
        <Link href={`/feed/${row.articleId}`} className="hover:underline">
          {row.sourceName ?? "source"}
          {row.articleTitle ? `: ${row.articleTitle}` : ""}
        </Link>
        {" · "}
        {row.effectiveDate ? `effective ${fullDate(row.effectiveDate)}` : fullDate(row.publishedAt)}
      </p>
    </li>
  );
}

function FilterChip({
  on,
  onClick,
  children,
}: {
  on: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      aria-pressed={on}
      onClick={onClick}
      className={cn(
        "rounded-control border px-2.5 py-1 text-small transition-colors",
        on ? "border-primary bg-primary text-on-primary" : "border-border text-text-muted hover:text-text"
      )}
    >
      {children}
    </button>
  );
}

/** "PKR_per_litre" as people write it. */
function unitLabel(unit: string | null): string {
  return (unit ?? "").replace(/_/g, " ");
}

/**
 * A commodity's readings in the shape the price chart already draws.
 *
 * The chart was written for the dependencies page, whose history carries
 * corroboration counts and a window change. A fact reading has neither, so
 * those are filled honestly: one source per point, and the change the
 * summary computed.
 */
function asHistory(item: FactCommodity): DependencyHistory {
  const points = item.readings.map((reading) => ({
    date: reading.date,
    value: reading.value,
    unit: item.unit,
    articleId: reading.articleId,
    sourceName: reading.sourceName,
    evidence: null,
    corroborations: 1,
  }));
  const latest = points[points.length - 1] ?? null;
  const previous = points[points.length - 2] ?? null;
  return {
    slug: item.commodity,
    label: titleCase(item.commodity),
    unit: unitLabel(item.unit),
    category: "",
    rangeKey: "",
    ranges: [],
    points,
    searchedTerms: [],
    latest,
    previous,
    change: item.change,
    windowChange: item.change,
    direction: item.change === null ? "flat" : item.change > 0 ? "up" : item.change < 0 ? "down" : "flat",
    hasData: points.length > 0,
    plottable: item.plottable,
  };
}

export default function Page() {
  return (
    <Suspense fallback={<Skeleton className="h-96" />}>
      <FactsPage />
    </Suspense>
  );
}

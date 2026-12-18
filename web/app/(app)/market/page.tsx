"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { TopicBreakdownChart } from "@/components/charts";
import {
  Card,
  CardBody,
  CardHeader,
  Badge,
  EmptyState,
  PageHeader,
  Segmented,
  SkeletonCard,
} from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { ago, figure, label, percent } from "@/lib/format";
import type { Market } from "@/lib/types";

const WINDOW_LABELS: Record<number, string> = {
  30: "30 days",
  90: "3 months",
  180: "6 months",
  365: "1 year",
};

/**
 * Markets & Industries.
 *
 * One row per industry the product knows, and for the one chosen: how
 * much reporting reached the topics that industry follows, split by topic;
 * the latest of it; and the printed figures for the things that industry
 * buys. Counts and printed figures only -- no model scores a market or
 * writes an outlook here. A quiet industry reads as quiet.
 *
 * The reader's own industry is marked, and is the one open when the page
 * has no industry in its URL.
 */
function MarketsPage() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();

  const days = Number(params.get("days") ?? "90") || 90;
  const { data, isLoading, error } = useQuery({
    queryKey: ["markets", days],
    queryFn: () => api.markets({ days }),
  });

  function update(patch: Record<string, string | number | undefined>) {
    const next = new URLSearchParams(params.toString());
    for (const [key, value] of Object.entries(patch)) {
      if (value === undefined || value === "") next.delete(key);
      else next.set(key, String(value));
    }
    const query = next.toString();
    router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
  }

  if (isLoading) return <SkeletonCard lines={6} />;
  if (error || !data) {
    return <EmptyState title="Could not load the markets." description={(error as Error | null)?.message} />;
  }

  const chosenSlug = params.get("industry") || data.mine || data.items[0]?.slug;
  const chosen = data.items.find((item) => item.slug === chosenSlug) ?? null;
  const busiest = Math.max(1, ...data.items.map((item) => item.articleCount));

  return (
    <div className="space-y-5">
      <PageHeader
        title="Markets"
        lede="How much reporting reached each industry, and what was priced."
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

      <div className="grid gap-5 lg:grid-cols-[18rem_1fr]">
        {/* --------------------------------------------------- industries */}
        <Card className="self-start">
          <CardHeader
            title="Industries"
            help="The bar is how much reporting reached the industry's topics, against the busiest."
          />
          <CardBody className="p-0">
            <ul className="divide-y divide-border">
              {data.items.map((item) => {
                const on = item.slug === chosenSlug;
                return (
                  <li key={item.slug}>
                    <button
                      type="button"
                      aria-pressed={on}
                      onClick={() => update({ industry: item.slug })}
                      className={cn(
                        "block w-full px-4 py-2.5 text-start transition-colors",
                        on ? "bg-positive-soft" : "hover:bg-sunken"
                      )}
                    >
                      <div className="flex items-baseline justify-between gap-2">
                        <span className={cn("truncate text-body", on && "font-medium")}>
                          {item.label}
                        </span>
                        <span className="tabular shrink-0 text-small text-text-subtle">
                          {item.articleCount}
                        </span>
                      </div>
                      <div className="mt-1.5 h-1 w-full rounded-control bg-border">
                        <div
                          className={cn(
                            "h-1 rounded-control",
                            item.urgentCount > 0 ? "bg-negative" : "bg-text-subtle"
                          )}
                          style={{ width: `${Math.round((item.articleCount / busiest) * 100)}%` }}
                        />
                      </div>
                      {item.mine && (
                        <span className="mt-1 inline-block text-min text-positive-text">yours</span>
                      )}
                    </button>
                  </li>
                );
              })}
            </ul>
          </CardBody>
        </Card>

        {/* ------------------------------------------------------- market */}
        {chosen ? <MarketDetail market={chosen} /> : <EmptyState title="Pick an industry." />}
      </div>
    </div>
  );
}

function MarketDetail({ market }: { market: Market }) {
  const router = useRouter();

  return (
    <div className="space-y-5">
      <div className="grid gap-3 sm:grid-cols-3">
        <Tile label="Reached its topics" value={market.articleCount} hint="articles in the period" />
        <Tile
          label="Marked urgent"
          value={market.urgentCount}
          hint="taking effect within days"
          tone={market.urgentCount > 0 ? "cost" : undefined}
        />
        <Tile
          label="Figures printed"
          value={market.commodities.reduce((sum, item) => sum + item.count, 0)}
          hint={`for ${market.commodities.length} of the things it buys`}
        />
      </div>

      {market.articleCount === 0 ? (
        <EmptyState
          title={`Nothing reached ${market.label.toLowerCase()} in this period.`}
          description="That is a count of what our sources published on the topics this industry follows, not a judgement about the market. A longer period may hold more."
        />
      ) : (
        <Card>
          <CardHeader
            title="By topic"
            help="What the industry follows, and how much of each arrived. The solid part was marked urgent. Click a bar to open the feed on it."
          />
          <CardBody className="py-2">
            <TopicBreakdownChart
              rows={market.topics.map((row) => ({
                topic: row.topic,
                label: label(row.topic),
                count: row.count,
                urgent: row.urgent,
              }))}
              onSelect={(topic) => router.push(`/feed?topic=${encodeURIComponent(topic)}`)}
            />
          </CardBody>
        </Card>
      )}

      {market.commodities.length > 0 && (
        <Card>
          <CardHeader
            title="What it buys, as printed"
            help="The latest figure an article printed for each input, and how far it moved from the first reading in the period. One reading has no move."
          />
          <CardBody className="p-0">
            <ul className="divide-y divide-border">
              {market.commodities.map((item) => (
                <li
                  key={item.commodity}
                  className="flex items-baseline justify-between gap-3 px-4 py-2.5"
                >
                  <Link
                    href={`/costs/prices?commodity=${encodeURIComponent(item.commodity)}`}
                    className="text-body hover:underline"
                  >
                    {label(item.commodity)}
                  </Link>
                  <span className="tabular text-body">
                    {item.latestValue !== null ? figure(item.latestValue) : <span className="text-text-subtle">No price yet</span>}
                    <span className="ms-1 text-small text-text-subtle">
                      {(item.unit ?? "").replace(/_/g, " ")}
                    </span>
                    {item.change !== null ? (
                      <span
                        className={cn(
                          "ms-3 text-small font-medium",
                          item.change > 0
                            ? "text-negative-text"
                            : item.change < 0
                              ? "text-positive-text"
                              : "text-text-subtle"
                        )}
                      >
                        {item.change === 0 ? "unchanged" : percent(item.change, true)}
                      </span>
                    ) : (
                      <span className="ms-3 text-min text-text-subtle">{item.count} reading</span>
                    )}
                  </span>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
      )}

      {market.latest.length > 0 && (
        <Card>
          <CardHeader title="Latest" help="The most recent reporting on this industry's topics." />
          <CardBody className="p-0">
            <ul className="divide-y divide-border">
              {market.latest.map((item) => (
                <li key={item.articleId} className="px-4 py-2.5">
                  <div className="flex flex-wrap items-center gap-2 text-min text-text-subtle">
                    {item.urgency === "high" && <Badge tone="negative">urgent</Badge>}
                    {item.topic && <Badge>{label(item.topic)}</Badge>}
                    <span>{item.sourceName}</span>
                    <span aria-hidden="true">·</span>
                    <span>{ago(item.publishedAt)}</span>
                  </div>
                  <Link
                    href={`/feed/${item.articleId}`}
                    className="mt-1 block text-body hover:underline"
                  >
                    {item.title}
                  </Link>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
      )}
    </div>
  );
}

function Tile({
  label,
  value,
  hint,
  tone,
}: {
  label: string;
  value: number;
  hint: string;
  tone?: "cost";
}) {
  return (
    <div className="rounded-card border border-border bg-surface px-4 py-3">
      <p className="text-min font-medium uppercase tracking-[0.07em] text-text-subtle">{label}</p>
      <p
        className={cn(
          "tabular mt-1.5 text-kpi leading-none font-semibold",
          tone === "cost" && value > 0 ? "text-negative-text" : "text-text"
        )}
      >
        {value}
      </p>
      <p className="mt-1.5 text-small text-text-subtle">{hint}</p>
    </div>
  );
}

export default function Page() {
  return (
    <Suspense fallback={<SkeletonCard lines={6} />}>
      <MarketsPage />
    </Suspense>
  );
}

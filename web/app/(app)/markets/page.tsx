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
  Chip,
  Empty,
  PageHeader,
  Segmented,
  Skeleton,
} from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { ago, percent, titleCase } from "@/lib/format";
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

  if (isLoading) return <Skeleton className="h-96" />;
  if (error || !data) {
    return <Empty title="Could not load the markets." hint={(error as Error | null)?.message} />;
  }

  const chosenSlug = params.get("industry") || data.mine || data.items[0]?.slug;
  const chosen = data.items.find((item) => item.slug === chosenSlug) ?? null;
  const busiest = Math.max(1, ...data.items.map((item) => item.articleCount));

  return (
    <div className="space-y-5">
      <PageHeader
        title="Markets & Industries"
        lede="How much of the reporting we collected reached each industry's concerns, and what the press printed a figure for. Counts, not opinions."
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
            hint="The bar is how much reporting reached the industry's topics, against the busiest."
          />
          <CardBody className="p-0">
            <ul className="divide-y divide-line">
              {data.items.map((item) => {
                const on = item.slug === chosenSlug;
                return (
                  <li key={item.slug}>
                    <button
                      type="button"
                      aria-pressed={on}
                      onClick={() => update({ industry: item.slug })}
                      className={cn(
                        "block w-full px-4 py-2.5 text-left transition-colors",
                        on ? "bg-olive-soft" : "hover:bg-ivory"
                      )}
                    >
                      <div className="flex items-baseline justify-between gap-2">
                        <span className={cn("truncate text-sm", on && "font-medium")}>
                          {item.label}
                        </span>
                        <span className="tabular shrink-0 text-xs text-ink-subtle">
                          {item.articleCount}
                        </span>
                      </div>
                      <div className="mt-1.5 h-1 w-full rounded-sm bg-line">
                        <div
                          className={cn(
                            "h-1 rounded-sm",
                            item.urgentCount > 0 ? "bg-terracotta" : "bg-ink-subtle"
                          )}
                          style={{ width: `${Math.round((item.articleCount / busiest) * 100)}%` }}
                        />
                      </div>
                      {item.mine && (
                        <span className="mt-1 inline-block text-2xs text-olive-ink">yours</span>
                      )}
                    </button>
                  </li>
                );
              })}
            </ul>
          </CardBody>
        </Card>

        {/* ------------------------------------------------------- market */}
        {chosen ? <MarketDetail market={chosen} /> : <Empty title="Pick an industry." />}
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
        <Empty
          title={`Nothing reached ${market.label.toLowerCase()} in this period.`}
          hint="That is a count of what our sources published on the topics this industry follows, not a judgement about the market. A longer period may hold more."
        />
      ) : (
        <Card>
          <CardHeader
            title="By topic"
            hint="What the industry follows, and how much of each arrived. The solid part was marked urgent. Click a bar to open the feed on it."
          />
          <CardBody className="py-2">
            <TopicBreakdownChart
              rows={market.topics.map((row) => ({
                topic: row.topic,
                label: titleCase(row.topic),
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
            hint="The latest figure an article printed for each input, and how far it moved from the first reading in the period. One reading has no move."
          />
          <CardBody className="p-0">
            <ul className="divide-y divide-line">
              {market.commodities.map((item) => (
                <li
                  key={item.commodity}
                  className="flex items-baseline justify-between gap-3 px-4 py-2.5"
                >
                  <Link
                    href={`/facts?commodity=${encodeURIComponent(item.commodity)}`}
                    className="text-sm hover:underline"
                  >
                    {titleCase(item.commodity)}
                  </Link>
                  <span className="tabular text-sm">
                    {item.latestValue !== null ? item.latestValue.toLocaleString() : "—"}
                    <span className="ml-1 text-xs text-ink-subtle">
                      {(item.unit ?? "").replace(/_/g, " ")}
                    </span>
                    {item.change !== null ? (
                      <span
                        className={cn(
                          "ml-3 text-xs font-medium",
                          item.change > 0
                            ? "text-terracotta-ink"
                            : item.change < 0
                              ? "text-olive-ink"
                              : "text-ink-subtle"
                        )}
                      >
                        {item.change === 0 ? "unchanged" : percent(item.change, true)}
                      </span>
                    ) : (
                      <span className="ml-3 text-2xs text-ink-subtle">{item.count} reading</span>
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
          <CardHeader title="Latest" hint="The most recent reporting on this industry's topics." />
          <CardBody className="p-0">
            <ul className="divide-y divide-line">
              {market.latest.map((item) => (
                <li key={item.articleId} className="px-4 py-2.5">
                  <div className="flex flex-wrap items-center gap-2 text-2xs text-ink-subtle">
                    {item.urgency === "high" && <Chip tone="cost">urgent</Chip>}
                    {item.topic && <Chip>{titleCase(item.topic)}</Chip>}
                    <span>{item.sourceName}</span>
                    <span aria-hidden="true">·</span>
                    <span>{ago(item.publishedAt)}</span>
                  </div>
                  <Link
                    href={`/feed/${item.articleId}`}
                    className="mt-1 block text-sm hover:underline"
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
    <div className="rounded-lg border border-line bg-paper px-4 py-3">
      <p className="text-2xs font-medium uppercase tracking-[0.07em] text-ink-subtle">{label}</p>
      <p
        className={cn(
          "tabular mt-1.5 text-2xl leading-none font-semibold",
          tone === "cost" && value > 0 ? "text-terracotta-ink" : "text-ink"
        )}
      >
        {value}
      </p>
      <p className="mt-1.5 text-xs text-ink-subtle">{hint}</p>
    </div>
  );
}

export default function Page() {
  return (
    <Suspense fallback={<Skeleton className="h-96" />}>
      <MarketsPage />
    </Suspense>
  );
}

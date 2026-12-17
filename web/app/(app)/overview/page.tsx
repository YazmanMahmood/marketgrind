"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";

import { SparkChart, TopicBreakdownChart } from "@/components/charts";
import { EventCard } from "@/components/event-card";
import {
  Card,
  CardBody,
  CardHeader,
  Empty,
  EstimateFootnote,
  PageHeader,
  Skeleton,
  Stat,
} from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { percent, range, titleCase } from "@/lib/format";
import { byTopic } from "@/lib/topics";
import type { Indicator } from "@/lib/types";

/**
 * The overview.
 *
 * Four numbers, the prices this business buys drawn as lines, what needs
 * attention, and the rest. Nothing on the page explains itself in a
 * paragraph: a figure a reader cannot understand from its label and the
 * page it opens is a figure that should not be on an overview.
 *
 * Every figure comes from a row the pipeline wrote; where there is nothing,
 * the page says what is missing rather than filling the space. Exposure is
 * a percentage of monthly cost, as the brief asks: a share of cost is
 * comparable between businesses and survives a reader declining to say
 * what they turn over.
 */
export default function OverviewPage() {
  const router = useRouter();
  const { data, isLoading, error } = useQuery({
    queryKey: ["overview"],
    queryFn: api.overview,
  });

  if (isLoading) {
    return (
      <div className="space-y-6">
        <Skeleton className="h-9 w-48" />
        <Skeleton className="h-24" />
        <Skeleton className="h-28" />
        <Skeleton className="h-72" />
      </div>
    );
  }

  if (error) {
    return <Empty title="Could not load the overview." hint={(error as Error).message} />;
  }
  if (!data) return null;

  const { stats, risks, opportunities, recent, companies, indicators } = data;
  const hasAnything = risks.length + opportunities.length + recent.length > 0;
  const topics = byTopic([...risks, ...opportunities, ...recent]);
  const prices = indicators.filter((indicator) => indicator.plottable).slice(0, 4);
  const inTheNews = companies.filter((company) => company.mentions > 0);
  const today = new Date().toLocaleDateString("en-GB", {
    weekday: "long",
    day: "numeric",
    month: "long",
  });

  return (
    <div className="space-y-6">
      <PageHeader
        title="Overview"
        lede={
          stats.totalItems > 0
            ? `${today} · ${stats.totalItems} development${stats.totalItems === 1 ? "" : "s"} this week`
            : `${today} · a quiet week`
        }
      />

      {/* ------------------------------------------------------ the numbers */}
      {stats.totalItems > 0 && (
        <Card>
          <div className="grid divide-y divide-border sm:grid-cols-2 sm:divide-y-0 sm:divide-x lg:grid-cols-4">
            <Stat
              flush
              label="Needs attention"
              value={stats.urgentCount}
              hint="within days"
              tone={stats.urgentCount > 0 ? "cost" : "neutral"}
              href="/feed?urgency=high"
            />
            <Stat
              flush
              label="About your business"
              value={stats.specificCount}
              hint={`of ${stats.totalItems} this week`}
              href="/feed"
            />
            {stats.canPrice ? (
              <Stat
                flush
                label="Cost exposure"
                value={
                  stats.exposurePctHigh > 0
                    ? range(stats.exposurePctLow, stats.exposurePctHigh, percent)
                    : "—"
                }
                hint={
                  stats.exposurePctHigh > 0
                    ? `of monthly cost · ${stats.pricedCount} priced`
                    : "nothing priced yet"
                }
                tone={stats.exposurePctHigh > 0 ? "cost" : "neutral"}
                href="/costs"
              />
            ) : (
              <Stat
                flush
                label="Cost exposure"
                value="—"
                hint="add your cost split to price this"
                tone="caution"
                href="/settings"
              />
            )}
            <Stat
              flush
              label="In your favour"
              value={opportunities.length}
              hint={
                opportunities.length === 1
                  ? "change that saves you money"
                  : "changes that save you money"
              }
              tone={opportunities.length > 0 ? "saving" : "neutral"}
              href="/market/opportunities"
            />
          </div>
        </Card>
      )}

      {/* ---------------------------------------------------------- prices */}
      {prices.length > 0 && (
        <Card>
          <CardHeader
            title="Prices you buy"
            help="Figures printed in an article and checked against its text. Nothing is estimated."
            action={
              <Link href="/costs/prices" className="text-small text-text-subtle hover:text-text">
                All prices
              </Link>
            }
          />
          <div
            className={cn(
              "grid divide-y divide-border sm:divide-y-0 sm:divide-x",
              prices.length >= 4
                ? "sm:grid-cols-2 lg:grid-cols-4"
                : prices.length === 3
                  ? "sm:grid-cols-3"
                  : "sm:grid-cols-2"
            )}
          >
            {prices.map((indicator) => (
              <PriceTile key={indicator.commodity} indicator={indicator} />
            ))}
          </div>
        </Card>
      )}

      {!hasAnything ? (
        <Empty
          title="Nothing yet."
          hint="Nothing has matched your business in the last seven days."
          action={
            <Link href="/settings" className="text-body font-medium text-positive-text hover:underline">
              Review what you watch →
            </Link>
          }
        />
      ) : (
        <>
          <div className="grid gap-6 xl:grid-cols-3">
            {/* ------------------------------------------------ attention */}
            <div className="xl:col-span-2">
              <Card>
                <CardHeader
                  title="Needs your attention"
                  help="Ranked by what it may cost you, then by how specific it is to your business."
                />
                <CardBody className="py-0">
                  {risks.length > 0 ? (
                    risks.map((event) => <EventCard key={event.id} event={event} compact />)
                  ) : (
                    <p className="py-8 text-center text-small text-text-subtle">Nothing pressing.</p>
                  )}
                </CardBody>
              </Card>
            </div>

            <div className="space-y-6">
              {topics.length > 0 && (
                <Card>
                  <CardHeader
                    title="By topic"
                    help="How many items reached you under each topic. The solid part was marked urgent. Click a bar to open the feed on it."
                  />
                  <CardBody className="py-2">
                    <TopicBreakdownChart
                      rows={topics}
                      onSelect={(topic) => router.push(`/feed?topic=${encodeURIComponent(topic)}`)}
                    />
                  </CardBody>
                </Card>
              )}

              {opportunities.length > 0 && (
                <Card>
                  <CardHeader title="In your favour" />
                  <CardBody className="py-0">
                    {opportunities.map((event) => (
                      <EventCard key={event.id} event={event} compact />
                    ))}
                  </CardBody>
                </Card>
              )}

              {companies.length > 0 && (
                <Card>
                  <CardHeader
                    title="Companies you watch"
                    action={
                      <Link href="/competitors" className="text-small text-text-subtle hover:text-text">
                        All
                      </Link>
                    }
                  />
                  <CardBody className="py-1">
                    {(inTheNews.length > 0 ? inTheNews : companies.slice(0, 5)).map((company) => (
                      <div
                        key={company.id}
                        className="flex items-baseline justify-between gap-3 border-b border-border py-2 last:border-b-0"
                      >
                        <div className="min-w-0">
                          <p className="truncate text-body">{company.name}</p>
                          {company.latestHeadline && company.latestArticleId && (
                            <Link
                              href={`/feed/${company.latestArticleId}`}
                              className="line-clamp-1 text-min text-text-subtle hover:underline"
                            >
                              {company.latestHeadline}
                            </Link>
                          )}
                        </div>
                        <span className="tabular shrink-0 text-min text-text-subtle">
                          {company.mentions > 0 ? company.mentions : "quiet"}
                        </span>
                      </div>
                    ))}
                  </CardBody>
                </Card>
              )}
            </div>
          </div>

          {/* ------------------------------------------------ everything else */}
          {recent.length > 0 && (
            <Card>
              <CardHeader
                title="Also this week"
                action={
                  <Link href="/feed" className="text-small text-text-subtle hover:text-text">
                    See all
                  </Link>
                }
              />
              <CardBody className="py-0">
                {recent.slice(0, 8).map((event) => (
                  <EventCard key={event.id} event={event} compact />
                ))}
              </CardBody>
            </Card>
          )}

          <EstimateFootnote />
        </>
      )}
    </div>
  );
}

/**
 * One price the business buys: its name, the latest printed figure, how far
 * it has moved over the window, and the line itself. Terracotta when it is
 * rising, because the reader is watching their costs, not a portfolio.
 */
function PriceTile({ indicator }: { indicator: Indicator }) {
  const last = indicator.points[indicator.points.length - 1];
  const change = indicator.change ?? 0;
  const rising = change > 0;
  return (
    <Link href="/costs/prices" className="block min-w-0 px-5 py-4 transition-colors hover:bg-sunken/60">
      <div className="flex items-baseline justify-between gap-2">
        <span className="truncate text-small font-medium text-text-muted">
          {titleCase(indicator.label)}
        </span>
        {indicator.change !== null && (
          <span
            className={cn(
              "tabular text-small",
              rising ? "text-negative-text" : change < 0 ? "text-positive-text" : "text-text-subtle"
            )}
          >
            {percent(indicator.change, true)}
          </span>
        )}
      </div>
      <p className="tabular mt-1 font-serif text-h2 leading-none">
        {last.value.toLocaleString()}
        {indicator.unit && (
          <span className="ml-1.5 font-sans text-min text-text-subtle">{indicator.unit}</span>
        )}
      </p>
      <SparkChart points={indicator.points} rising={rising} height={34} />
    </Link>
  );
}

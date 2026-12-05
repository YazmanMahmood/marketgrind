"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { ComparisonChart, IndicatorChart } from "@/components/charts";
import { EventCard } from "@/components/event-card";
import {
  Card,
  CardBody,
  CardHeader,
  Chip,
  Empty,
  EstimateFootnote,
  Skeleton,
  Stat,
} from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { percent, range } from "@/lib/format";

/**
 * The overview.
 *
 * Answers five questions in order and contains nothing that serves another:
 * what changed, does it affect me, what could it cost, who is moving, what
 * should I do. Every figure comes from a row the pipeline wrote; where there
 * is nothing, the page says what is missing rather than filling the space.
 *
 * Exposure is a percentage of monthly cost, as the brief asks. The rupee
 * figures exist on the same payload but are not what this page leads with:
 * a share of cost is comparable between businesses and survives a reader
 * declining to say what they turn over.
 */
export default function OverviewPage() {
  const { data, isLoading, error } = useQuery({
    queryKey: ["overview"],
    queryFn: api.overview,
  });

  if (isLoading) {
    return (
      <div className="space-y-5">
        <Skeleton className="h-8 w-64" />
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
          {Array.from({ length: 5 }).map((_, index) => (
            <Skeleton key={index} className="h-24" />
          ))}
        </div>
        <Skeleton className="h-72" />
      </div>
    );
  }

  if (error) {
    return <Empty title="Could not load the overview." hint={(error as Error).message} />;
  }
  if (!data) return null;

  const { stats, risks, opportunities, recent, indicators, companies } = data;
  const hasAnything = risks.length + opportunities.length + recent.length > 0;

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-xl font-semibold tracking-tight">Overview</h1>
        <p className="mt-1 text-sm text-ink-muted">
          {stats.totalItems > 0 ? (
            <>
              {stats.totalItems} development{stats.totalItems === 1 ? "" : "s"} in the
              last seven days
              {stats.specificCount > 0 && (
                <>
                  , {stats.specificCount} of them about your trade or something you
                  buy
                </>
              )}
              .
            </>
          ) : (
            <>Nothing has reached you in the last seven days.</>
          )}
        </p>
      </header>

      {/* ------------------------------------------------------ indicators */}
      {stats.totalItems > 0 && (
        <>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
            <Stat
              label="Needs attention"
              value={stats.urgentCount}
              hint="taking effect within days"
              tone={stats.urgentCount > 0 ? "cost" : "neutral"}
            />
            <Stat
              label="About your business"
              value={stats.specificCount}
              hint="your trade, your inputs, a company you watch"
            />
            <Stat
              label="Cost exposure"
              value={
                stats.exposurePctHigh > 0
                  ? range(stats.exposurePctLow, stats.exposurePctHigh, percent)
                  : "—"
              }
              hint={
                stats.exposurePctHigh > 0
                  ? `of monthly cost, across ${stats.pricedCount} priced change${
                      stats.pricedCount === 1 ? "" : "s"
                    }`
                  : "nothing priced yet"
              }
              tone={stats.exposurePctHigh > 0 ? "cost" : "neutral"}
            />
            <Stat
              label="Working in your favour"
              value={opportunities.length}
              hint="changes that save you money"
              tone={opportunities.length > 0 ? "saving" : "neutral"}
            />
            <Stat
              label="Companies in the news"
              value={companies.filter((company) => company.mentions > 0).length}
              hint={`of ${companies.length} you watch`}
            />
          </div>

          {stats.exposurePctHigh > 0 && (
            <p className="-mt-3 text-2xs text-ink-subtle">
              Exposure adds up the distinct changes below — several outlets
              reporting one price revision are counted once. It is a direction,
              not an invoice.
            </p>
          )}
        </>
      )}

      {!stats.canPrice && (
        <Card>
          <CardBody className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-ink-muted">
              Tell us roughly how your monthly costs are split and we will put a
              figure on each of these instead of saying we cannot.
            </p>
            <Link
              href="/profile"
              className="text-sm font-medium text-olive-ink hover:underline"
            >
              Fill in your cost profile →
            </Link>
          </CardBody>
        </Card>
      )}

      {!hasAnything ? (
        <Empty
          title="Nothing yet."
          hint="Nothing has matched your business in the last seven days. That is usually good news, but if it stays quiet you may be watching too little."
          action={
            <Link
              href="/profile"
              className="text-sm font-medium text-olive-ink hover:underline"
            >
              Review what you watch →
            </Link>
          }
        />
      ) : (
        <>
          {/* -------------------------------------------- risks and savings */}
          <div className="grid gap-5 xl:grid-cols-3">
            <div className="xl:col-span-2">
              <Card>
                <CardHeader
                  title="What needs your attention"
                  hint="Ranked by what it may cost you, then by how specific it is to your business."
                />
                <CardBody className="py-0">
                  {risks.length > 0 ? (
                    risks.map((event) => <EventCard key={event.id} event={event} />)
                  ) : (
                    <p className="py-6 text-center text-xs text-ink-subtle">
                      Nothing pressing.
                    </p>
                  )}
                </CardBody>
              </Card>
            </div>

            <div className="space-y-5">
              {opportunities.length > 0 && (
                <Card>
                  <CardHeader title="Working in your favour" />
                  <CardBody className="py-0">
                    {opportunities.map((event) => (
                      <EventCard key={event.id} event={event} />
                    ))}
                  </CardBody>
                </Card>
              )}

              {companies.length > 0 && (
                <Card>
                  <CardHeader
                    title="Companies you watch"
                    action={
                      <Link
                        href="/competitors"
                        className="text-xs text-ink-subtle hover:text-ink"
                      >
                        Manage
                      </Link>
                    }
                  />
                  <CardBody className="space-y-2 py-3">
                    {companies.map((company) => (
                      <div
                        key={company.id}
                        className="flex items-start justify-between gap-3"
                      >
                        <div className="min-w-0">
                          <p className="truncate text-sm">{company.name}</p>
                          {company.latestHeadline && company.latestArticleId && (
                            <Link
                              href={`/feed/${company.latestArticleId}`}
                              className="line-clamp-1 text-2xs text-ink-subtle hover:underline"
                            >
                              {company.latestHeadline}
                            </Link>
                          )}
                        </div>
                        {company.mentions > 0 ? (
                          <Chip>{company.mentions} mention{company.mentions === 1 ? "" : "s"}</Chip>
                        ) : (
                          <span className="text-2xs whitespace-nowrap text-ink-subtle">
                            nothing this week
                          </span>
                        )}
                      </div>
                    ))}
                  </CardBody>
                </Card>
              )}
            </div>
          </div>

          {/* ---------------------------------------------- what you depend on */}
          <Card>
            <CardHeader
              title="What you depend on"
              hint="Only the figures your business depends on, and only prices printed in an article and checked against its text."
            />
            <CardBody>
              {indicators.length === 0 ? (
                <p className="py-6 text-center text-xs text-ink-subtle">
                  No price history yet for what you buy. It builds up as articles
                  naming those figures come through.
                </p>
              ) : (
                <>
                  <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
                    {indicators.map((indicator) => (
                      <div
                        key={indicator.commodity}
                        className="rounded-md border border-line p-3"
                      >
                        <div className="flex items-baseline justify-between gap-2">
                          <span className="text-sm font-medium capitalize">
                            {indicator.label}
                          </span>
                          {indicator.change !== null && (
                            <span
                              className={`tabular text-xs ${
                                indicator.direction === "up"
                                  ? "text-terracotta-ink"
                                  : indicator.direction === "down"
                                    ? "text-olive-ink"
                                    : "text-ink-subtle"
                              }`}
                            >
                              {percent(indicator.change, true)}
                            </span>
                          )}
                        </div>
                        <p className="tabular mt-0.5 text-lg font-semibold">
                          {indicator.points.at(-1)?.value ?? "—"}
                          <span className="ml-1 text-2xs font-normal text-ink-subtle">
                            {indicator.unit}
                          </span>
                        </p>
                        <IndicatorChart indicator={indicator} height={88} />
                      </div>
                    ))}
                  </div>

                  {indicators.filter((indicator) => indicator.plottable).length > 1 && (
                    <div className="mt-5 border-t border-line pt-4">
                      <p className="mb-2 text-xs font-medium">
                        Change since the first reading
                      </p>
                      <ComparisonChart indicators={indicators} height={220} />
                      <p className="mt-1 text-2xs text-ink-subtle">
                        Rebased to percentage change so a price per bag and a rate
                        per dollar can share an axis. These are percentage changes,
                        not percentage points.
                      </p>
                    </div>
                  )}
                </>
              )}
            </CardBody>
          </Card>

          {/* ------------------------------------------------ everything else */}
          {recent.length > 0 && (
            <Card>
              <CardHeader
                title="Everything else"
                action={
                  <Link href="/feed" className="text-xs text-ink-subtle hover:text-ink">
                    See all
                  </Link>
                }
              />
              <CardBody className="py-0">
                {recent.map((event) => (
                  <EventCard key={event.id} event={event} />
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

"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";

import { TopicBreakdownChart } from "@/components/charts";
import { DependencyPanel } from "@/components/dependency-panel";
import { EventCard } from "@/components/event-card";
import {
  Card,
  CardBody,
  CardHeader,
  Chip,
  Empty,
  EstimateFootnote,
  PageHeader,
  Skeleton,
  Stat,
} from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { percent, range } from "@/lib/format";
import { byTopic } from "@/lib/topics";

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
 *
 * Every tile is a door. The figure on it is the answer to "how many"; the
 * page it opens is the answer to "which". The topic chart is the same idea
 * drawn: each bar is a count of things that reached this reader, and
 * clicking it opens the feed on that topic.
 */
export default function OverviewPage() {
  const router = useRouter();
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

  const { stats, risks, opportunities, recent, companies } = data;
  const hasAnything = risks.length + opportunities.length + recent.length > 0;
  const topics = byTopic([...risks, ...opportunities, ...recent]);
  const inTheNews = companies.filter((company) => company.mentions > 0).length;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Overview"
        lede={
          stats.totalItems > 0 ? (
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
          )
        }
      />

      {/* ------------------------------------------------------ indicators */}
      {stats.totalItems > 0 && (
        <>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
            <Stat
              label="Needs attention"
              value={stats.urgentCount}
              hint="taking effect within days"
              tone={stats.urgentCount > 0 ? "cost" : "neutral"}
              href="/feed?urgency=high"
            />
            <Stat
              label="About your business"
              value={stats.specificCount}
              hint="your trade, your inputs, a company you watch"
              href="/feed"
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
              href="/impact"
            />
            <Stat
              label="Working in your favour"
              value={opportunities.length}
              hint="changes that save you money"
              tone={opportunities.length > 0 ? "saving" : "neutral"}
              href="/impact"
            />
            <Stat
              label="Companies in the news"
              value={inTheNews}
              hint={`of ${companies.length} you watch`}
              href="/competitors"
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
              href="/settings"
              className="text-sm font-medium text-olive-ink hover:underline"
            >
              Fill in your cost profile →
            </Link>
          </CardBody>
        </Card>
      )}

      {/* ------------------------------------------------ what you depend on */}
      {/*
        Outside the "has anything matched" branch on purpose. What a business
        buys does not depend on whether an article reached them this week, and
        a new account that sees nothing but "Nothing yet." has been told less
        than we know. This panel is the one thing on the page that is true on
        day one.
      */}
      <DependencyPanel />

      {!hasAnything ? (
        <Empty
          title="Nothing yet."
          hint="Nothing has matched your business in the last seven days. That is usually good news, but if it stays quiet you may be watching too little."
          action={
            <Link
              href="/settings"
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
              {topics.length > 0 && (
                <Card>
                  <CardHeader
                    title="What reached you, by topic"
                    hint="A count of items, not an estimate. The solid part is what was marked urgent. Click a bar to open the feed on it."
                  />
                  <CardBody className="py-2">
                    <TopicBreakdownChart
                      rows={topics}
                      onSelect={(topic) =>
                        router.push(`/feed?topic=${encodeURIComponent(topic)}`)
                      }
                    />
                  </CardBody>
                </Card>
              )}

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

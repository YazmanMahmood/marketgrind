"use client";

import { useQuery } from "@tanstack/react-query";
import { Inbox, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, useSyncExternalStore } from "react";

import { TopicBreakdownChart } from "@/components/charts";
import { SparkChart, TrendArrow } from "@/components/charts";
import { EventCard } from "@/components/event-card";
import { WatchNextList } from "@/components/watch-next";
import {
  Button,
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  EstimateFootnote,
  Kpi,
  MoneyRange,
  PageHeader,
  SkeletonCard,
  SkeletonKpis,
  SkeletonRows,
} from "@/components/ui/primitives";
import { Freshness } from "@/components/freshness";
import { SharedWithYou } from "@/components/notes-share";
import { api } from "@/lib/api";
import { byTopic } from "@/lib/topics";
import type { CostProfile, OverviewStats } from "@/lib/types";

/**
 * Today.
 *
 * What needs attention, then four numbers, then who is in the news and
 * what the week was about. Nothing on the page explains itself in a
 * paragraph: a figure a reader cannot understand from its label and the
 * page it opens is a figure that should not be here.
 *
 * Every figure comes from a row the pipeline wrote; where there is nothing
 * the tile says what would produce something, in words, never a dash. The
 * one banner on the page is the one that unlocks the figures: the three
 * inputs that let a change be priced, named, with a link to the form.
 */
export default function TodayPage() {
  const router = useRouter();
  const overview = useQuery({ queryKey: ["overview"], queryFn: api.overview });
  // The same query the settings page uses, cached a minute with it: the
  // banner needs to know which of three inputs are missing, and the API
  // already answers that in the cost profile.
  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings });

  const today = new Date().toLocaleDateString("en-GB", {
    weekday: "long",
    day: "numeric",
    month: "long",
  });

  if (overview.isLoading) {
    return (
      <div className="space-y-6">
        <PageHeader title="Today" lede={today} />
        <SkeletonRows rows={5} />
        <SkeletonKpis />
        <SkeletonCard />
      </div>
    );
  }

  if (overview.error || !overview.data) {
    return (
      <div className="space-y-6">
        <PageHeader title="Today" lede={today} />
        <EmptyState
          title="Today could not be loaded. Try again in a moment."
          action={<Button onClick={() => overview.refetch()}>Try again</Button>}
        />
      </div>
    );
  }

  const { stats, risks, opportunities, recent, companies } = overview.data;
  const hasAnything = risks.length + opportunities.length + recent.length > 0;
  const topics = byTopic([...risks, ...opportunities, ...recent]);
  const attention = risks.slice(0, 5);
  const inTheNews = companies.filter((company) => company.mentions > 0);
  const watched = (inTheNews.length > 0 ? inTheNews : companies).slice(0, 6);
  const missing = settings.data ? missingInputs(settings.data.costs) : [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Today"
        lede={
          stats.totalItems > 0
            ? `${today} · ${stats.totalItems} development${stats.totalItems === 1 ? "" : "s"} this week`
            : `${today} · a quiet week`
        }
        action={<Freshness kind="sourcesCheckedAt" />}
      />

      {missing.length > 0 && <ProfileBanner missing={missing} />}

      {!hasAnything ? (
        <EmptyState
          icon={Inbox}
          title="Nothing has matched your business in the last seven days."
          action={
            <Link
              href="/settings"
              className="text-body font-medium text-text underline-offset-2 hover:underline"
            >
              Review what you watch
            </Link>
          }
        />
      ) : (
        <>
          <div className="grid gap-6 xl:grid-cols-3">
            <div className="space-y-6 xl:col-span-2">
              {/* ------------------------------------------------ attention */}
              <Card>
                <CardHeader
                  title="Needs your attention"
                  hint={
                    attention.length > 0 ? `${attention.length} of ${stats.urgentCount}` : undefined
                  }
                  help="Ranked by what it may cost you, then by how specific it is to your business."
                  action={
                    stats.urgentCount > attention.length ? (
                      <Link
                        href="/feed?urgency=high"
                        className="text-small text-text-subtle hover:text-text"
                      >
                        See all
                      </Link>
                    ) : undefined
                  }
                />
                <CardBody className="py-1">
                  {attention.length > 0 ? (
                    attention.map((event) => <EventCard key={event.id} event={event} />)
                  ) : (
                    <p className="py-6 text-center text-body text-text-subtle">
                      Nothing pressing this week.
                    </p>
                  )}
                </CardBody>
              </Card>

              {/* ------------------------------------------------ the numbers */}
              <div className="grid grid-cols-2 divide-y divide-border rounded-card border border-border bg-surface md:grid-cols-4 md:divide-x md:divide-y-0">
                <Kpi
                  flush
                  label="Needs attention"
                  value={stats.urgentCount}
                  caption="within days"
                  tone={stats.urgentCount > 0 ? "negative" : "neutral"}
                  href="/feed?urgency=high"
                  trend={<DailyTrend stats={stats} pick="urgent" current={stats.urgentCount} previous={stats.previousUrgent} />}
                />
                <Kpi
                  flush
                  label="About your business"
                  value={stats.specificCount}
                  caption={`of ${stats.totalItems} this week`}
                  href="/feed"
                  trend={<DailyTrend stats={stats} pick="specific" current={stats.specificCount} previous={stats.previousSpecific} />}
                />
                {stats.canPrice ? (
                  <Kpi
                    flush
                    label="Cost exposure"
                    value={
                      stats.exposureAmountHigh > 0 ? (
                        <MoneyRange
                          low={stats.exposureAmountLow}
                          high={stats.exposureAmountHigh}
                          currency={stats.currency}
                        />
                      ) : undefined
                    }
                    caption={
                      stats.exposureAmountHigh > 0
                        ? `a month · ${stats.pricedCount} priced`
                        : "Nothing priced yet this week"
                    }
                    tone="negative"
                    href="/costs"
                  />
                ) : (
                  <Kpi
                    flush
                    label="Cost exposure"
                    caption="Add your costs to see this"
                    href="/settings#costs"
                  />
                )}
                <Kpi
                  flush
                  label="In your favour"
                  value={opportunities.length}
                  caption={
                    opportunities.length === 1
                      ? "change that saves you money"
                      : "changes that save you money"
                  }
                  tone={opportunities.length > 0 ? "positive" : "neutral"}
                  href="/market/opportunities"
                />
              </div>

              {/* ------------------------------------------------ the rest */}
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
                  <CardBody className="py-1">
                    {recent.slice(0, 5).map((event) => (
                      <EventCard key={event.id} event={event} />
                    ))}
                  </CardBody>
                </Card>
              )}
            </div>

            {/* ---------------------------------------------------- side */}
            <div className="space-y-6">
              <SharedWithYou />
              <NextFortnight />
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
                    <ul className="divide-y divide-border">
                      {watched.map((company) => (
                        <li
                          key={company.id}
                          className="flex items-baseline justify-between gap-3 py-2"
                        >
                          <div className="min-w-0">
                            <Link
                              href={`/competitors/${company.id}`}
                              className="block truncate text-body font-medium underline-offset-2 hover:underline"
                            >
                              {company.name}
                            </Link>
                            {company.latestHeadline && company.latestArticleId ? (
                              <Link
                                href={`/feed/${company.latestArticleId}`}
                                className="line-clamp-1 text-small text-text-subtle underline-offset-2 hover:text-text hover:underline"
                              >
                                {company.latestHeadline}
                              </Link>
                            ) : (
                              <p className="text-small text-text-subtle">Nothing this week</p>
                            )}
                          </div>
                          {company.mentions > 0 && (
                            <span className="tabular shrink-0 text-small text-text-subtle">
                              {company.mentions}
                            </span>
                          )}
                        </li>
                      ))}
                    </ul>
                  </CardBody>
                </Card>
              )}

              {topics.length > 0 && (
                <Card>
                  <CardHeader
                    title="By topic"
                    help="How many items reached you under each topic. The darker part was marked urgent. Click a bar to open the feed on it."
                  />
                  <CardBody className="py-2">
                    <TopicBreakdownChart
                      rows={topics}
                      onSelect={(topic) => router.push(`/feed?topic=${encodeURIComponent(topic)}`)}
                    />
                  </CardBody>
                </Card>
              )}
            </div>
          </div>

          <EstimateFootnote />
        </>
      )}
    </div>
  );
}

/* -- the profile banner ------------------------------------------------- */

export type MissingInput = "monthly revenue" | "cost split" | "imported or USD share";

/**
 * Which of the three inputs that let a change be priced are still empty.
 *
 * A cost split of all zeros is one nobody filled in; so is an imported
 * share of zero beside a USD share of zero. Monthly revenue is null until
 * given. The list is the banner's text, so the reader is told exactly
 * what to add rather than "complete your profile".
 */
export function missingInputs(costs: CostProfile): MissingInput[] {
  const out: MissingInput[] = [];
  if (costs.monthlyRevenue === null) out.push("monthly revenue");
  const split =
    costs.pctRawMaterials +
    costs.pctFuelTransport +
    costs.pctEnergy +
    costs.pctLabour +
    costs.pctOther;
  if (split <= 0) out.push("cost split");
  if (costs.pctImportedMaterials <= 0 && costs.pctUsdExposure <= 0) {
    out.push("imported or USD share");
  }
  return out;
}

const DISMISS_KEY = "mg-profile-banner";

/** Nothing outside this tab changes the flag, so there is nothing to subscribe to. */
function subscribeNothing(): () => void {
  return () => {};
}

/** Whether this session already put the banner away. False on the server. */
function readDismissed(): boolean {
  try {
    return sessionStorage.getItem(DISMISS_KEY) === "1";
  } catch {
    return false;
  }
}

function ProfileBanner({ missing }: { missing: MissingInput[] }) {
  // Session storage is outside React, so it is read as an external store:
  // the server snapshot says "not dismissed" and the browser's own answer
  // replaces it on hydration without a second render pass.
  const stored = useSyncExternalStore(subscribeNothing, readDismissed, () => false);
  const [dismissed, setDismissed] = useState(false);
  if (stored || dismissed) return null;

  const count = missing.length;
  return (
    <div
      role="region"
      aria-label="Complete your profile"
      className="flex items-start gap-3 rounded-card border border-attention/30 bg-attention-soft px-4 py-3 text-attention-text"
    >
      <div className="min-w-0 flex-1">
        <p className="text-body font-medium">
          Add {count === 1 ? "one detail" : `${count} details`} to see what changes cost you
        </p>
        <p className="mt-0.5 text-small">
          Still needed: {list(missing)}.{" "}
          <Link href="/settings#costs" className="font-medium underline underline-offset-2">
            Add them in your business profile
          </Link>
        </p>
      </div>
      <button
        type="button"
        aria-label="Dismiss for now"
        onClick={() => {
          setDismissed(true);
          try {
            sessionStorage.setItem(DISMISS_KEY, "1");
          } catch {
            // Dismissed for this render anyway; storage was a convenience.
          }
        }}
        className="-m-2 grid h-10 w-10 shrink-0 place-items-center rounded-control hover:bg-attention/15"
      >
        <X className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
      </button>
    </div>
  );
}

function list(items: string[]): string {
  if (items.length <= 1) return items.join("");
  return `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;
}

/**
 * A fortnight of one count as a sparkline, and this week against last.
 * Counts have no side, so both are neutral; a busy week is not a cost.
 */
function DailyTrend({
  stats,
  pick,
  current,
  previous,
}: {
  stats: OverviewStats;
  pick: "urgent" | "specific";
  current: number;
  previous: number | undefined;
}) {
  const daily = stats.daily ?? [];
  if (daily.length < 2) return null;
  return (
    <>
      <SparkChart
        tone="neutral"
        height={24}
        rising={false}
        label={pick === "urgent" ? "Urgent items a day" : "Items about your business a day"}
        points={daily.map((day) => ({ date: day.date, value: day[pick] }))}
      />
      <TrendArrow current={current} previous={previous} />
    </>
  );
}

/** "Next 14 days" on Today: the first five dated events from official calendars. */
function NextFortnight() {
  const calendar = useQuery({ queryKey: ["calendar", "14"], queryFn: () => api.calendar(14) });
  if (!calendar.data) return null;
  return (
    <Card>
      <CardHeader
        title="Next 14 days"
        help="Dates from official calendars only: central banks, statistics offices, tax authorities and regulators. Nothing here is a forecast."
        action={
          <Link href="/market/calendar" className="text-small text-text-subtle hover:text-text">
            All
          </Link>
        }
      />
      <CardBody className="py-1">
        <WatchNextList data={calendar.data} compact />
      </CardBody>
    </Card>
  );
}

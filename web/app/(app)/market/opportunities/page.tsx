"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { EventCard } from "@/components/event-card";
import {
  Card,
  CardBody,
  CardHeader,
  Badge,
  EmptyState,
  EstimateFootnote,
  PageHeader,
  Segmented,
  SkeletonCard,
  Kpi,
} from "@/components/ui/primitives";
import { OpenTenders } from "@/components/open-tenders";
import { api } from "@/lib/api";
import { fullDate, moneyIn, percent, range, safeHttpUrl, label } from "@/lib/format";

const WINDOW_LABELS: Record<number, string> = {
  30: "30 days",
  90: "3 months",
  180: "6 months",
  365: "1 year",
};

/**
 * Opportunities.
 *
 * The other column of the ledger, gathered from three places that already
 * exist rather than from a model asked to find silver linings: changes the
 * estimator priced as lowering this business's costs; tenders and new
 * projects that reached the reader; and notices still showing on a watched
 * company's own website that say its service is interrupted, which is the
 * reader's opening and which the company said itself.
 *
 * Each section is empty when there is nothing, and says so.
 */
function OpportunitiesPage() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const days = Number(params.get("days") ?? "90") || 90;

  const { data, isLoading, error } = useQuery({
    queryKey: ["opportunities", days],
    queryFn: () => api.opportunities({ days }),
  });

  if (isLoading) return <SkeletonCard lines={6} />;
  if (error || !data) {
    return <EmptyState title="Could not load opportunities." description={(error as Error | null)?.message} />;
  }

  const format = moneyIn(data.currency);
  const nothing =
    data.savings.length === 0 && data.tenders.length === 0 && data.disruptions.length === 0;

  return (
    <div className="space-y-5">
      <PageHeader
        title="Opportunities"
        lede="Costs that fell, work to bid for, rivals on the back foot."
        action={
          <Segmented
            label="Period"
            options={(data.windowChoices.length ? data.windowChoices : [90]).map((choice) => ({
              value: choice,
              label: WINDOW_LABELS[choice] ?? `${choice} days`,
            }))}
            value={data.windowDays}
            onChange={(value) => {
              const next = new URLSearchParams(params.toString());
              next.set("days", String(value));
              router.replace(`${pathname}?${next.toString()}`, { scroll: false });
            }}
          />
        }
      />

      <div className="grid gap-3 sm:grid-cols-3">
        <Kpi
          label="Saved you"
          value={data.savings.length > 0 ? range(data.savingLow, data.savingHigh, format) : undefined}
          caption={
            data.savings.length > 0
              ? `a month, across ${data.savings.length} change${data.savings.length === 1 ? "" : "s"}`
              : data.canPrice
                ? "nothing priced as a saving in this period"
                : "needs your cost profile to price anything"
          }
          tone={data.savings.length > 0 ? "positive" : "neutral"}
          href="/costs"
        />
        <Kpi
          label="Tenders and projects"
          value={data.tendersTotal}
          caption="reported in your market"
          href="/feed?topic=tenders"
        />
        <Kpi
          label="Rivals disrupted"
          value={data.disruptions.length}
          caption="notices still showing on their own sites"
          tone={data.disruptions.length > 0 ? "positive" : "neutral"}
          href="/competitors"
        />
      </div>

      {nothing && (
        <EmptyState
          title="Nothing working in your favour yet, as far as we can see."
          description="Savings appear when a priced change lowers your costs; tenders when the reporting we collect names one in your market; disruptions when a watched company's own website says its service is interrupted. A longer period may hold some."
        />
      )}

      {data.disruptions.length > 0 && (
        <Card>
          <CardHeader
            title="Rivals saying they are disrupted"
            help="In their own words, on their own website, still showing. A competitor's suspended service is work looking for a supplier."
          />
          <CardBody className="p-0">
            <ul className="divide-y divide-border">
              {data.disruptions.map((row) => (
                <li key={row.notice.id} className="px-4 py-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-body font-medium">{row.companyName}</span>
                    <Badge tone="negative">showing now</Badge>
                    <span className="text-min text-text-subtle">
                      since {fullDate(row.notice.firstSeenAt)}
                    </span>
                  </div>
                  <blockquote className="mt-1 border-s-2 border-border ps-3 text-body text-text">
                    “{row.notice.text}”
                  </blockquote>
                  <p className="mt-1 text-min text-text-subtle">
                    <a
                      href={safeHttpUrl(row.notice.url)}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="hover:underline"
                    >
                      Their page
                    </a>
                  </p>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
      )}

      {data.savings.length > 0 && (
        <Card>
          <CardHeader
            title="What saved you money"
            help="Each is a range, never netted against a cost. The smaller end is the more cautious figure."
            action={
              <Link href="/costs" className="text-small text-text-subtle hover:text-text">
                How each was worked out
              </Link>
            }
          />
          <CardBody className="p-0">
            <ul className="divide-y divide-border">
              {data.savings.map((change) => (
                <li key={change.articleId} className="px-4 py-3">
                  <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                    <Link
                      href={`/feed/${change.articleId}`}
                      className="min-w-0 flex-1 text-body hover:underline"
                    >
                      {change.title}
                    </Link>
                    <span className="tabular text-body font-medium whitespace-nowrap text-positive-text">
                      saves {range(change.amountLow, change.amountHigh, format)}
                    </span>
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-2 text-min text-text-subtle">
                    {change.topic && <Badge>{label(change.topic)}</Badge>}
                    {change.pctLow !== null && change.pctHigh !== null && (
                      <span>{range(change.pctLow, change.pctHigh, percent)} of monthly cost</span>
                    )}
                    <span>{fullDate(change.publishedAt)}</span>
                  </div>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
      )}

      <OpenTenders />

      {data.tenders.length > 0 && (
        <Card>
          <CardHeader
            title="Tenders and new projects"
            help="Reporting on the tenders topic that reached your business. Each item says why."
            action={
              <Link href="/feed?topic=tenders" className="text-small text-text-subtle hover:text-text">
                All {data.tendersTotal}
              </Link>
            }
          />
          <CardBody className="py-0">
            {data.tenders.map((event) => (
              <EventCard key={event.id} event={event} />
            ))}
          </CardBody>
        </Card>
      )}

      {data.savings.length > 0 && <EstimateFootnote />}
    </div>
  );
}

export default function Page() {
  return (
    <Suspense fallback={<SkeletonCard lines={6} />}>
      <OpportunitiesPage />
    </Suspense>
  );
}

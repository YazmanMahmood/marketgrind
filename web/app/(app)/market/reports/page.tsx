"use client";

import { useQueries } from "@tanstack/react-query";
import { Printer } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import {
  Button,
  Card,
  CardBody,
  CardHeader,
  Badge,
  EmptyState,
  EstimateFootnote,
  PageHeader,
  Segmented,
  SkeletonCard,
} from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { figure, fullDate, label, moneyIn, percent, range } from "@/lib/format";

const WINDOW_LABELS: Record<number, string> = {
  30: "30 days",
  90: "3 months",
  180: "6 months",
  365: "1 year",
};

/**
 * Reports.
 *
 * One printable document for a period, assembled from what the other
 * pages already serve: the week's headline figures, what the market cost
 * and saved, what moved in price, what competitors did, and the two briefs
 * if they have been written. Nothing is computed here that is not computed
 * elsewhere, so a figure on the report is the same figure on the page it
 * came from, and every section links back to that page.
 *
 * "Print" is the browser's own print, which also saves a PDF. The print
 * stylesheet drops the navigation and the controls and keeps the content.
 */
function ReportsPage() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const days = Number(params.get("days") ?? "90") || 90;

  const [overview, impact, facts, opportunities, competitive, market] = useQueries({
    queries: [
      { queryKey: ["overview"], queryFn: api.overview },
      { queryKey: ["impact", days], queryFn: () => api.impact(days) },
      { queryKey: ["facts", undefined, days, 1], queryFn: () => api.facts({ days, limit: 50 }) },
      { queryKey: ["opportunities", days], queryFn: () => api.opportunities({ days }) },
      { queryKey: ["competitive-analysis", days], queryFn: () => api.competitiveAnalysis({ days }) },
      { queryKey: ["market-analysis", days], queryFn: () => api.marketAnalysis({ days }) },
    ],
  });

  const all = [overview, impact, facts, opportunities, competitive, market];
  if (all.some((q) => q.isLoading)) return <SkeletonCard lines={6} />;

  const failed = all.find((q) => q.error);
  if (failed) {
    return <EmptyState title="Could not assemble the report." description={(failed.error as Error).message} />;
  }
  if (
    !overview.data ||
    !impact.data ||
    !facts.data ||
    !opportunities.data ||
    !competitive.data ||
    !market.data
  ) {
    return null;
  }

  const money = moneyIn(impact.data.currency);
  const moved = facts.data.commodities.filter((c) => c.change !== null).slice(0, 8);
  const activeRows = competitive.data.rows.filter(
    (r) => r.developments + r.findings + r.notices > 0
  );
  const today = new Date();
  const since = new Date(today.getTime() - days * 86_400_000);

  return (
    <div className="space-y-5">
      <PageHeader
        title="Report"
        lede="A printable summary of the period. Every section links to its source."
        action={
          <div className="flex items-center gap-2 print:hidden">
            <Segmented
              label="Period"
              options={[30, 90, 180, 365].map((choice) => ({
                value: choice,
                label: WINDOW_LABELS[choice],
              }))}
              value={days}
              onChange={(value) => {
                const next = new URLSearchParams(params.toString());
                next.set("days", String(value));
                router.replace(`${pathname}?${next.toString()}`, { scroll: false });
              }}
            />
            <Button variant="primary" onClick={() => window.print()}>
              <Printer className="h-3.5 w-3.5" /> Print or save as PDF
            </Button>
          </div>
        }
      />

      <div className="space-y-5">
        <p className="text-small text-text-subtle">
          {fullDate(since.toISOString())} to {fullDate(today.toISOString())} · prepared{" "}
          {fullDate(today.toISOString())}
        </p>

        {/* ------------------------------------------------- headline */}
        <Card>
          <CardHeader title="This week" action={<Back href="/overview" />} />
          <CardBody>
            <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <Figure label="Developments" value={overview.data.stats.totalItems} />
              <Figure label="Needing attention" value={overview.data.stats.urgentCount} />
              <Figure label="About your business" value={overview.data.stats.specificCount} />
              <Figure
                label="Companies in the news"
                value={overview.data.companies.filter((c) => c.mentions > 0).length}
                hint={`of ${overview.data.companies.length} watched`}
              />
            </dl>
          </CardBody>
        </Card>

        {/* ------------------------------------------------- impact */}
        <Card>
          <CardHeader
            title="What the market did to your costs"
            hint={`${impact.data.pricedCount} of ${impact.data.considered} changes could be priced.`}
            action={<Back href="/costs" />}
          />
          <CardBody>
            <dl className="grid gap-3 sm:grid-cols-2">
              <Figure
                label="Added to your costs"
                value={
                  impact.data.costs.length
                    ? range(impact.data.costLow, impact.data.costHigh, money)
                    : "Nothing priced"
                }
                hint={`a month, across ${impact.data.costs.length} change${impact.data.costs.length === 1 ? "" : "s"}`}
                tone="negative"
              />
              <Figure
                label="Saved you"
                value={
                  impact.data.savings.length
                    ? range(impact.data.savingLow, impact.data.savingHigh, money)
                    : "Nothing priced"
                }
                hint={`a month, across ${impact.data.savings.length} change${impact.data.savings.length === 1 ? "" : "s"}`}
                tone="positive"
              />
            </dl>
            {impact.data.costs.length + impact.data.savings.length > 0 && (
              <ul className="mt-3 divide-y divide-border border-t border-border">
                {[...impact.data.costs, ...impact.data.savings].slice(0, 10).map((change) => (
                  <li
                    key={change.articleId}
                    className="flex items-baseline justify-between gap-3 py-1.5 text-body"
                  >
                    <span className="min-w-0 flex-1 truncate">{change.title}</span>
                    <span
                      className={`tabular whitespace-nowrap ${change.isSaving ? "text-positive-text" : "text-negative-text"}`}
                    >
                      {change.isSaving ? "saves " : ""}
                      {range(change.amountLow, change.amountHigh, money)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            {!impact.data.canPrice && (
              <p className="mt-2 text-small text-text-subtle">
                Nothing can be priced until the cost profile in settings is filled in.
              </p>
            )}
          </CardBody>
        </Card>

        {/* ------------------------------------------------- facts */}
        <Card>
          <CardHeader
            title="What moved in price"
            help="First printed reading in the period against the latest. One reading is not a move."
            action={<Back href="/costs/prices" />}
          />
          <CardBody className="p-0">
            {moved.length === 0 ? (
              <p className="px-4 py-4 text-body text-text-muted">
                No commodity was printed twice in the period.
              </p>
            ) : (
              <ul className="divide-y divide-border">
                {moved.map((item) => (
                  <li
                    key={item.commodity}
                    className="flex items-baseline justify-between gap-3 px-4 py-2 text-body"
                  >
                    <span>{label(item.commodity)}</span>
                    <span className="tabular">
                      {figure(item.latestValue)}{" "}
                      <span className="text-small text-text-subtle">
                        {(item.unit ?? "").replace(/_/g, " ")}
                      </span>
                      <span
                        className={`ms-3 text-small font-medium ${item.change! > 0 ? "text-negative-text" : item.change! < 0 ? "text-positive-text" : "text-text-subtle"}`}
                      >
                        {item.change === 0 ? "unchanged" : percent(item.change, true)}
                      </span>
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </CardBody>
        </Card>

        {/* ------------------------------------------------- competitors */}
        <Card>
          <CardHeader
            title="What competitors did"
            help="Companies with something recorded in the period: what articles reported, what they announced, what their websites said."
            action={<Back href="/competitors/analysis" />}
          />
          <CardBody className="p-0">
            {activeRows.length === 0 ? (
              <p className="px-4 py-4 text-body text-text-muted">
                Nothing was recorded about the companies you watch in this period.
              </p>
            ) : (
              <ul className="divide-y divide-border">
                {activeRows.map((row) => (
                  <li
                    key={row.companyId}
                    className="flex flex-wrap items-baseline justify-between gap-2 px-4 py-2 text-body"
                  >
                    <span>
                      {row.name}
                      <span className="ms-2 text-min text-text-subtle">
                        {label(row.relationship)}
                      </span>
                    </span>
                    <span className="tabular text-small text-text-muted">
                      {row.developments} reported · {row.findings} announced · {row.notices}{" "}
                      notice{row.notices === 1 ? "" : "s"}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            {competitive.data.written && (
              <div className="border-t border-border px-4 py-3">
                <p className="text-body">{competitive.data.overall}</p>
                <ul className="mt-2 space-y-1">
                  {competitive.data.briefs
                    .filter((b) => b.pressure)
                    .map((b) => (
                      <li key={b.name} className="text-body">
                        <Badge
                          tone={
                            b.pressure === "high"
                              ? "negative"
                              : b.pressure === "medium"
                                ? "attention"
                                : "neutral"
                          }
                        >
                          {b.pressure}
                        </Badge>{" "}
                        <span className="font-medium">{b.name}</span>: {b.summary}
                      </li>
                    ))}
                </ul>
                <p className="mt-2 text-min text-text-subtle">
                  From the competitive brief, which cites its evidence on its own page.
                </p>
              </div>
            )}
          </CardBody>
        </Card>

        {/* ------------------------------------------------- market brief */}
        {market.data.written && (
          <Card>
            <CardHeader title="The market, in brief" action={<Back href="/market/analysis" />} />
            <CardBody className="space-y-3">
              {market.data.overall && <p className="text-body">{market.data.overall}</p>}
              {market.data.themes.length > 0 && (
                <ul className="space-y-1 text-body">
                  {market.data.themes.map((t, i) => (
                    <li key={i}>
                      <span className="font-medium">{t.title}.</span> {t.text}
                    </li>
                  ))}
                </ul>
              )}
              {market.data.effects.length > 0 && (
                <div>
                  <p className="mb-1 text-min tracking-wide text-text-subtle uppercase">
                    What it means for you
                  </p>
                  <ul className="list-disc space-y-0.5 ps-4 text-body">
                    {market.data.effects.map((e, i) => (
                      <li key={i}>{e.text}</li>
                    ))}
                  </ul>
                </div>
              )}
              <p className="text-min text-text-subtle">
                From the market brief, which cites its evidence on its own page.
              </p>
            </CardBody>
          </Card>
        )}

        {/* ------------------------------------------------- opportunities */}
        {(opportunities.data.tenders.length > 0 || opportunities.data.disruptions.length > 0) && (
          <Card>
            <CardHeader title="Working in your favour" action={<Back href="/market/opportunities" />} />
            <CardBody className="space-y-2">
              {opportunities.data.disruptions.map((d) => (
                <p key={d.notice.id} className="text-body">
                  <span className="font-medium">{d.companyName}</span> says on its website: “
                  {d.notice.text}”
                </p>
              ))}
              {opportunities.data.tenders.slice(0, 5).map((t) => (
                <p key={t.id} className="text-body">
                  <span className="text-text-subtle">Tender · </span>
                  {t.title}
                </p>
              ))}
            </CardBody>
          </Card>
        )}

        <EstimateFootnote />
      </div>
    </div>
  );
}

function Back({ href }: { href: string }) {
  return (
    <Link href={href} className="text-small text-text-subtle hover:text-text print:hidden">
      Open the page
    </Link>
  );
}

function Figure({
  label,
  value,
  hint,
  tone,
}: {
  label: string;
  value: React.ReactNode;
  hint?: string;
  tone?: "negative" | "positive";
}) {
  return (
    <div>
      <dt className="text-min font-medium tracking-[0.07em] text-text-subtle uppercase">{label}</dt>
      <dd
        className={`tabular mt-1 text-h2 font-semibold ${
          tone === "negative" ? "text-negative-text" : tone === "positive" ? "text-positive-text" : ""
        }`}
      >
        {value}
      </dd>
      {hint && <dd className="text-small text-text-subtle">{hint}</dd>}
    </div>
  );
}

export default function Page() {
  return (
    <Suspense fallback={<SkeletonCard lines={6} />}>
      <ReportsPage />
    </Suspense>
  );
}

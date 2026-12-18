"use client";

import { ExportLink } from "@/components/export-link";
import { useQuery } from "@tanstack/react-query";
import { Receipt } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { BandByTopicChart, MonthlyImpactChart, type BandRow } from "@/components/charts";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  EstimateFootnote,
  EvidenceQuote,
  Kpi,
  MoneyRange,
  PageHeader,
  Segmented,
  SkeletonCard,
  SkeletonKpis,
  SkeletonRows,
  Tooltip,
} from "@/components/ui/primitives";
import { WhatIfCard } from "@/components/what-if";
import { api } from "@/lib/api";
import { figure, fullDate, label, moneyIn, percent, range } from "@/lib/format";
import type { ImpactChange } from "@/lib/types";

/**
 * What it costs you.
 *
 * The estimator prices changes one at a time, riding along on a feed item.
 * This is the page that adds them up, and adding up is exactly what makes
 * it dangerous, so four rules run through it, every one inherited from
 * the backend:
 *
 *   **One entry per change, never per article.** Three outlets covering
 *   one OGRA revision are one fuel rise.
 *
 *   **Costs and savings are never netted.** Two totals, two colours.
 *
 *   **There is no expected case.** The band carries no distribution, so a
 *   midpoint would be a figure nothing computed. The smaller end is the
 *   better outcome for the reader, and the width is left alone.
 *
 *   **What could not be priced is part of the answer.** One line says how
 *   many, and the reasons sit behind a mark, because most of them are a
 *   question about the business nobody has answered yet.
 */

const RANGES: Array<{ days: number; label: string }> = [
  { days: 30, label: "30 days" },
  { days: 90, label: "3 months" },
  { days: 180, label: "6 months" },
  { days: 365, label: "1 year" },
];

export default function CostsPage() {
  const [days, setDays] = useState(90);
  const [open, setOpen] = useState<number | null>(null);

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["impact", days],
    queryFn: () => api.impact(days),
  });

  const period = (
    <Segmented
      label="Period"
      options={RANGES.map((option) => ({ value: option.days, label: option.label }))}
      value={days}
      onChange={setDays}
    />
  );

  if (isLoading) {
    return (
      <div className="space-y-5">
        <PageHeader title="What it costs you" action={period} />
        <SkeletonKpis count={2} />
        <SkeletonCard lines={5} />
      </div>
    );
  }
  if (error || !data) {
    return (
      <div className="space-y-5">
        <PageHeader title="What it costs you" action={period} />
        <EmptyState
          title="Your cost figures could not be loaded. Try again in a moment."
          action={<Button onClick={() => refetch()}>Try again</Button>}
        />
      </div>
    );
  }

  const format = moneyIn(data.currency);
  // Priced at nought is not priced: a change the estimator could put a
  // figure on, and the figure was zero, is the same as nothing.
  const nothingPriced = data.pricedCount === 0 || (data.costHigh === 0 && data.savingHigh === 0);
  const costsByTopic = bandsByTopic(data.costs);
  const savingsByTopic = bandsByTopic(data.savings);
  const unpriced = data.unpricedCount;

  return (
    <div className="space-y-5">
      <PageHeader
        title="What it costs you"
        lede={`${data.pricedCount} of ${data.considered} change${data.considered === 1 ? "" : "s"} in this period could be priced against your business. Ranges, not point estimates: the smaller end is the better outcome for you.`}
        action={
          <div className="flex flex-wrap items-center gap-2">
            <ExportLink kind="estimates" />
            {period}
          </div>
        }
      />

      {/* ---------------------------------------------------- the two totals */}
      <div className="grid grid-cols-1 divide-y divide-border rounded-card border border-border bg-surface sm:grid-cols-2 sm:divide-x sm:divide-y-0">
        <Kpi
          flush
          label="Added to your costs"
          value={
            data.costs.length > 0 && data.costHigh > 0 ? (
              <MoneyRange low={data.costLow} high={data.costHigh} currency={data.currency} />
            ) : undefined
          }
          caption={
            data.costs.length > 0 && data.costHigh > 0
              ? `a month, across ${data.costs.length} change${data.costs.length === 1 ? "" : "s"}`
              : "Nothing added to your costs in this period"
          }
          tone="negative"
        />
        <Kpi
          flush
          label="Saved you"
          value={
            data.savings.length > 0 && data.savingHigh > 0 ? (
              <MoneyRange low={data.savingLow} high={data.savingHigh} currency={data.currency} />
            ) : undefined
          }
          caption={
            data.savings.length > 0 && data.savingHigh > 0
              ? `a month, across ${data.savings.length} change${data.savings.length === 1 ? "" : "s"}`
              : "Nothing saved you money in this period"
          }
          tone="positive"
        />
      </div>

      {nothingPriced ? (
        <EmptyState
          icon={Receipt}
          title={
            data.canPrice
              ? "Nothing in this period came with a figure we could put against your business. A longer period may hold one."
              : "We need a rough monthly revenue and your cost split before these can be turned into money."
          }
          // The one line below the list carries the link when there are
          // unpriced changes; the empty state repeats it only when there is
          // no such line to carry it.
          action={
            data.canPrice || unpriced > 0 ? undefined : (
              <Link
                href="/settings#costs"
                className="text-body font-medium text-text underline-offset-2 hover:underline"
              >
                Complete your profile
              </Link>
            )
          }
        />
      ) : (
        <>
          {data.costs.length > 0 && (
            <ChangeList
              title="What added to your costs"
              changes={data.costs}
              currency={data.currency}
              open={open}
              onToggle={(id) => setOpen(open === id ? null : id)}
            />
          )}

          {data.savings.length > 0 && (
            <ChangeList
              title="What saved you money"
              changes={data.savings}
              currency={data.currency}
              open={open}
              onToggle={(id) => setOpen(open === id ? null : id)}
            />
          )}
        </>
      )}

      {/* ------------------------------------------------------ the unpriced */}
      {unpriced > 0 && (
        <p className="flex flex-wrap items-center gap-x-1 text-body text-text-muted">
          <span>
            {unpriced} change{unpriced === 1 ? " couldn't" : "s couldn't"} be priced.
          </span>
          {!data.canPrice && (
            <Link href="/settings#costs" className="font-medium text-text underline underline-offset-2">
              Complete your profile
            </Link>
          )}
          {data.unpricedReasons.length > 0 && (
            <Tooltip
              label="Why not"
              content={data.unpricedReasons
                .map((row) => `${row.count} ${row.count === 1 ? "change" : "changes"}: ${row.reason}`)
                .join(" ")}
            />
          )}
        </p>
      )}

      <WhatIfCard />

      {/* ----------------------------------------------------------- charts */}
      {!nothingPriced && data.months.length > 1 && (
        <Card>
          <CardHeader
            title="By month"
            help="The solid bar is the nearer end of each month's range; the lighter part is how much wider it could be. A flat month is one where nothing could be priced."
          />
          <CardBody>
            <MonthlyImpactChart months={data.months} format={format} />
          </CardBody>
        </Card>
      )}

      {!nothingPriced && (costsByTopic.length > 1 || savingsByTopic.length > 1) && (
        <div className="grid gap-5 lg:grid-cols-2">
          {costsByTopic.length > 1 && (
            <Card>
              <CardHeader
                title="Costs, by kind of change"
                help="Each bar runs from the better end of the band to the worse. Nothing is drawn in between."
              />
              <CardBody className="py-2">
                <BandByTopicChart rows={costsByTopic} format={format} tone="cost" />
              </CardBody>
            </Card>
          )}
          {savingsByTopic.length > 1 && (
            <Card>
              <CardHeader
                title="Savings, by kind of change"
                help="The same drawing, for what worked in your favour."
              />
              <CardBody className="py-2">
                <BandByTopicChart rows={savingsByTopic} format={format} tone="saving" />
              </CardBody>
            </Card>
          )}
        </div>
      )}

      <EstimateFootnote />
    </div>
  );
}

/**
 * Add up each topic's bands, end to end. Low ends add to a low end and
 * high ends to a high end; there is still no midpoint. Changes with no
 * topic are left out of the picture, though still in the list.
 */
function bandsByTopic(changes: ImpactChange[]): BandRow[] {
  const rows = new Map<string, BandRow>();
  for (const change of changes) {
    if (!change.topic) continue;
    const row = rows.get(change.topic) ?? { label: label(change.topic), low: 0, high: 0, count: 0 };
    const ends = [Math.abs(change.amountLow), Math.abs(change.amountHigh)];
    row.low += Math.min(...ends);
    row.high += Math.max(...ends);
    row.count += 1;
    rows.set(change.topic, row);
  }
  return Array.from(rows.values());
}

function ChangeList({
  title,
  changes,
  currency,
  open,
  onToggle,
}: {
  title: string;
  changes: ImpactChange[];
  currency: string;
  open: number | null;
  onToggle: (articleId: number) => void;
}) {
  return (
    <Card>
      <CardHeader title={title} hint={`${changes.length} change${changes.length === 1 ? "" : "s"}`} />
      <CardBody className="py-0">
        <ul className="divide-y divide-border">
          {changes.map((change) => (
            <li key={change.articleId} className="py-3">
              <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                <Link
                  href={`/feed/${change.articleId}`}
                  className="min-w-0 flex-1 text-h3 font-semibold underline-offset-2 hover:underline"
                >
                  {change.title}
                </Link>
                <MoneyRange
                  className="text-body font-semibold"
                  low={change.amountLow}
                  high={change.amountHigh}
                  currency={currency}
                  per="month"
                  tone={change.isSaving ? "positive" : "negative"}
                />
              </div>

              <div className="mt-1 flex flex-wrap items-center gap-2 text-small text-text-subtle">
                {change.topic && <Badge>{label(change.topic)}</Badge>}
                {change.pctLow !== null && change.pctHigh !== null && (
                  <span>{range(change.pctLow, change.pctHigh, percent)} of monthly cost</span>
                )}
                {change.timeHorizon && <span>{change.timeHorizon}</span>}
                <span>{fullDate(change.publishedAt)}</span>
                <button
                  type="button"
                  onClick={() => onToggle(change.articleId)}
                  aria-expanded={open === change.articleId}
                  className="ms-auto min-h-8 text-text-muted underline-offset-2 hover:text-text hover:underline"
                >
                  {open === change.articleId ? "Hide the working" : "How was this worked out?"}
                </button>
              </div>

              {open === change.articleId && <Working articleId={change.articleId} />}
            </li>
          ))}
        </ul>
      </CardBody>
    </Card>
  );
}

/**
 * Where one figure came from.
 *
 * Fetched on demand rather than shipped with the list: most rows are never
 * opened, and the audit trail is the largest part of an estimate.
 * Everything here is a snapshot taken when the figure was computed: the
 * facts as read, the dials at the values then in force, the profile as it
 * stood.
 */
function Working({ articleId }: { articleId: number }) {
  const { data, isLoading, error } = useQuery({
    queryKey: ["impact-working", articleId],
    queryFn: () => api.impactWorking(articleId),
  });

  if (isLoading) return <SkeletonRows rows={2} className="mt-2" />;
  if (error || !data) return null;

  return (
    <div className="mt-3 space-y-3 rounded-control bg-sunken p-3">
      {data.explanation && <p className="text-small text-text-muted">{data.explanation}</p>}

      <Section title="Read from the article">
        {data.facts.length === 0 ? (
          <p className="text-small text-text-subtle">No figures were recorded.</p>
        ) : (
          <ul className="space-y-2">
            {data.facts.map((fact, index) => (
              <li key={index} className="text-small">
                <span className="text-text">
                  {label(fact.commodity ?? "figure")}
                  {fact.previousValue !== null && fact.newValue !== null && (
                    <>
                      {" "}
                      {figure(fact.previousValue)} to {figure(fact.newValue)}
                    </>
                  )}
                  {fact.unit && <span className="text-text-subtle"> {label(fact.unit)}</span>}
                </span>
                {fact.evidence && <EvidenceQuote className="mt-1" quote={fact.evidence} />}
              </li>
            ))}
          </ul>
        )}
      </Section>

      {data.assumptions.length > 0 && (
        <Section title="Assumed, not measured">
          <ul className="list-disc space-y-0.5 ps-4 text-small text-text-muted">
            {data.assumptions.map((line, index) => (
              <li key={index}>{line}</li>
            ))}
          </ul>
        </Section>
      )}

      {data.coefficients.length > 0 && (
        <Section title="Multiplied by">
          <ul className="space-y-0.5 text-small text-text-muted">
            {data.coefficients.map((dial) => (
              <li key={dial.key} className="flex flex-wrap items-baseline gap-2">
                <span className="text-text">{label(dial.key)}</span>
                <span className="tabular">
                  {figure(dial.low)} – {figure(dial.high)}
                </span>
                {dial.edited && <Badge tone="attention">Tuned</Badge>}
              </li>
            ))}
          </ul>
        </Section>
      )}

      {data.actions.length > 0 && (
        <Section title="What you could do">
          <ul className="list-disc space-y-0.5 ps-4 text-small text-text-muted">
            {data.actions.map((line, index) => (
              <li key={index}>{line}</li>
            ))}
          </ul>
        </Section>
      )}

      <p className="text-min text-text-subtle">
        Worked out {fullDate(data.computedAt)}
        {data.formulaVersion && <> · formula v{data.formulaVersion}</>}
        {data.confidence && <> · {data.confidence} confidence</>}
      </p>
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="space-y-1">
      <p className="text-overline font-semibold tracking-[0.06em] text-text-subtle uppercase">{title}</p>
      {children}
    </div>
  );
}

"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { BandByTopicChart, MonthlyImpactChart, type BandRow } from "@/components/charts";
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
import { fullDate, moneyIn, percent, range, safeHttpUrl, titleCase } from "@/lib/format";
import type { ImpactChange } from "@/lib/types";

/**
 * What the market did to this business's costs.
 *
 * The estimator has been computing these since Phase 4 and showing them one
 * at a time, riding along on a feed item. This is the page that adds them up,
 * and adding up is exactly what makes it dangerous — so four rules run
 * through it, every one inherited from the backend:
 *
 *   **One entry per change, never per article.** Three outlets covering one
 *   OGRA revision are one fuel rise. The backend deduplicates with the same
 *   rule the dashboard's exposure tile obeys, so the two cannot disagree.
 *
 *   **Costs and savings are never netted.** A diesel saving set against a
 *   cement rise hides both, and they are not the same decision: one is a
 *   windfall to bank, the other a bill to plan for. Two totals, two colours.
 *
 *   **There is no expected case.** The brief asks for best, expected and
 *   worst. The band comes from coefficient ranges and carries no
 *   distribution, so a midpoint would be a figure nothing computed, printed
 *   with more authority than either end it came from. This page labels which
 *   end is the better outcome and leaves the width alone.
 *
 *   **What could not be priced is part of the answer.** A matched article
 *   with no figure behind it is the estimator declining and saying why, and
 *   the why is usually a question about the business nobody has answered.
 *   Those are grouped, because forty articles blocked by one question is one
 *   thing to fix rather than forty.
 */

const RANGES: Array<{ days: number; label: string }> = [
  { days: 30, label: "30 days" },
  { days: 90, label: "3 months" },
  { days: 180, label: "6 months" },
  { days: 365, label: "1 year" },
];

export default function ImpactPage() {
  const [days, setDays] = useState(90);
  const [open, setOpen] = useState<number | null>(null);

  const { data, isLoading, error } = useQuery({
    queryKey: ["impact", days],
    queryFn: () => api.impact(days),
  });

  if (isLoading) return <Skeleton className="h-96" />;
  if (error || !data) {
    return (
      <Empty
        title="Could not load your impact figures"
        hint={(error as Error | null)?.message}
      />
    );
  }

  const format = moneyIn(data.currency);
  // Priced at nought is not priced: a change the estimator could put a
  // figure on, and the figure was zero, draws the same empty chart.
  const nothingPriced = data.pricedCount === 0 || (data.costHigh === 0 && data.savingHigh === 0);
  const costsByTopic = bandsByTopic(data.costs);
  const savingsByTopic = bandsByTopic(data.savings);

  return (
    <div className="space-y-4">
      <PageHeader
        title="Costs"
        lede={
          <>
            {data.pricedCount} of {data.considered} change
            {data.considered === 1 ? "" : "s"} in this period could be priced
            against your business.
          </>
        }
        action={
          <Segmented
            label="Period"
            options={RANGES.map((option) => ({ value: option.days, label: option.label }))}
            value={days}
            onChange={setDays}
          />
        }
      />

      {/* ---------------------------------------------------- the two totals */}
      <div className="grid gap-4 sm:grid-cols-2">
        <TotalCard
          label="Added to your costs"
          low={data.costLow}
          high={data.costHigh}
          count={data.costs.length}
          currency={data.currency}
          tone="cost"
        />
        <TotalCard
          label="Saved you"
          low={data.savingLow}
          high={data.savingHigh}
          count={data.savings.length}
          currency={data.currency}
          tone="saving"
        />
      </div>

      {/*
        Said once, under the figures, rather than repeated beside every band.
        A reader who understands the two ends once does not need telling
        eleven more times, and a caveat repeated is a caveat ignored.
      */}
      <p className="text-min text-text-subtle">
        Ranges, not point estimates: the smaller end is the better outcome for you.
      </p>

      {nothingPriced ? (
        <Empty
          title="Nothing priced yet"
          hint={
            data.canPrice
              ? "Nothing in this period came with a figure we could put against your business. A longer period may hold one."
              : "We need a rough monthly revenue before we can turn these into money. Settings takes a minute."
          }
        />
      ) : (
        <>
          {data.months.length > 1 && (
            <Card>
              <CardHeader
                title="Cost exposure by month"
                help="The solid bar is the nearer end of each month's range; the lighter part is how much wider it could be. A flat month is one where nothing could be priced."
              />
              <CardBody>
                <MonthlyImpactChart months={data.months} format={format} />
              </CardBody>
            </Card>
          )}

          {(costsByTopic.length > 1 || savingsByTopic.length > 1) && (
            <div className="grid gap-4 lg:grid-cols-2">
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

      {data.unpricedReasons.length > 0 && (
        <Card>
          <CardHeader
            title={`${data.unpricedCount} we could not price`}
            help="Not a gap in this page — the estimator declining, and saying why. Most of these are a question about your business nobody has answered yet."
          />
          <CardBody>
            <ul className="space-y-2">
              {data.unpricedReasons.map((row) => (
                <li key={row.reason} className="flex gap-3 text-body">
                  <span className="tabular-nums text-text-subtle">{row.count}</span>
                  <span className="text-text-muted">{row.reason}</span>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
      )}
    </div>
  );
}

/**
 * Add up each topic's bands, end to end.
 *
 * Low ends add to a low end and high ends to a high end; there is still no
 * midpoint and no figure in between. Magnitudes, because the page has
 * already split costs from savings and the chart is told which it holds.
 * Changes with no topic are left out of the picture — they are still in
 * the list below — because a bar labelled "untopiced" explains nothing.
 */
function bandsByTopic(changes: ImpactChange[]): BandRow[] {
  const rows = new Map<string, BandRow>();
  for (const change of changes) {
    if (!change.topic) continue;
    const row = rows.get(change.topic) ?? {
      label: titleCase(change.topic),
      low: 0,
      high: 0,
      count: 0,
    };
    const ends = [Math.abs(change.amountLow), Math.abs(change.amountHigh)];
    row.low += Math.min(...ends);
    row.high += Math.max(...ends);
    row.count += 1;
    rows.set(change.topic, row);
  }
  return Array.from(rows.values());
}

function TotalCard({
  label,
  low,
  high,
  count,
  currency,
  tone,
}: {
  label: string;
  low: number;
  high: number;
  count: number;
  currency: string;
  tone: "cost" | "saving";
}) {
  return (
    <Card>
      <CardBody>
        <p className="text-min font-medium tracking-[0.1em] text-text-subtle uppercase">{label}</p>
        <p
          className={cn(
            "tabular mt-2 font-serif text-h1 leading-none",
            tone === "cost" ? "text-negative-text" : "text-positive-text"
          )}
        >
          {count === 0 || high === 0 ? "—" : range(low, high, moneyIn(currency))}
        </p>
        <p className="mt-2 text-small text-text-subtle">
          {count === 0 || high === 0
            ? "nothing in this period"
            : `a month, across ${count} change${count === 1 ? "" : "s"}`}
        </p>
      </CardBody>
    </Card>
  );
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
      <CardHeader title={title} />
      <CardBody className="p-0">
        <ul className="divide-y divide-border">
          {changes.map((change) => (
            <li key={change.articleId} className="px-4 py-3">
              <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                <a
                  href={safeHttpUrl(change.url)}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="min-w-0 flex-1 text-body hover:underline"
                >
                  {change.title}
                </a>
                <span
                  className={cn(
                    "whitespace-nowrap text-body font-medium tabular-nums",
                    change.isSaving ? "text-positive-text" : "text-negative-text"
                  )}
                >
                  {range(change.amountLow, change.amountHigh, moneyIn(currency))}
                </span>
              </div>

              <div className="mt-1 flex flex-wrap items-center gap-2 text-min text-text-subtle">
                {change.topic && <Chip>{titleCase(change.topic)}</Chip>}
                {change.pctLow !== null && change.pctHigh !== null && (
                  <span>
                    {range(change.pctLow, change.pctHigh, percent)} of monthly cost
                  </span>
                )}
                {change.timeHorizon && <span>{change.timeHorizon}</span>}
                <span>{fullDate(change.publishedAt)}</span>
                <button
                  type="button"
                  onClick={() => onToggle(change.articleId)}
                  className="ml-auto text-text-muted underline-offset-2 hover:underline"
                >
                  {open === change.articleId
                    ? "Hide working"
                    : "How was this worked out?"}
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
 *
 * Everything here is a snapshot taken when the figure was computed — the
 * facts as read, the dials at the values then in force, the profile as it
 * stood. Explaining a figure with today's coefficients would not be
 * explaining that figure, which is the whole reason those columns exist.
 *
 * "Assumed, not measured" is its own section rather than a footnote. The
 * brief asks that verified figures be distinguishable from assumptions, and
 * a reader deciding whether to act on a number needs to see which parts of
 * it nobody measured.
 */
function Working({ articleId }: { articleId: number }) {
  const { data, isLoading, error } = useQuery({
    queryKey: ["impact-working", articleId],
    queryFn: () => api.impactWorking(articleId),
  });

  if (isLoading) return <Skeleton className="mt-2 h-24" />;
  if (error || !data) return null;

  return (
    <div className="mt-2 space-y-3 rounded-control border border-border bg-surface/60 p-3">
      {data.explanation && <p className="text-small text-text-muted">{data.explanation}</p>}

      <Section title="Read from the article">
        {data.facts.length === 0 ? (
          <p className="text-small text-text-subtle">No figures were recorded.</p>
        ) : (
          <ul className="space-y-1">
            {data.facts.map((fact, index) => (
              <li key={index} className="text-small">
                <span className="text-text">
                  {fact.commodity ?? "—"}
                  {fact.previousValue !== null && fact.newValue !== null && (
                    <>
                      {" "}
                      {fact.previousValue} → {fact.newValue}
                    </>
                  )}
                  {fact.unit && <span className="text-text-subtle"> {fact.unit}</span>}
                </span>
                {fact.evidence && (
                  <blockquote className="mt-0.5 border-l-2 border-border pl-2 text-text-subtle">
                    “{fact.evidence}”
                  </blockquote>
                )}
              </li>
            ))}
          </ul>
        )}
      </Section>

      {data.assumptions.length > 0 && (
        <Section title="Assumed, not measured">
          <ul className="list-disc space-y-0.5 pl-4 text-small text-text-muted">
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
              <li key={dial.key} className="flex items-baseline gap-2">
                <span className="text-text">{dial.key.replace(/_/g, " ")}</span>
                <span className="tabular-nums">
                  {dial.low} – {dial.high}
                </span>
                {dial.edited && <Chip tone="caution">tuned</Chip>}
              </li>
            ))}
          </ul>
        </Section>
      )}

      {data.actions.length > 0 && (
        <Section title="What you could do">
          <ul className="list-disc space-y-0.5 pl-4 text-small text-text-muted">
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
    <div>
      <p className="mb-1 text-min uppercase tracking-wide text-text-subtle">{title}</p>
      {children}
    </div>
  );
}

"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Plus, X } from "lucide-react";
import { useState } from "react";

import { PriceHistoryChart } from "@/components/charts";
import {
  Button,
  Card,
  CardBody,
  CardHeader,
  Chip,
  Empty,
  Skeleton,
} from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { fullDate, percent } from "@/lib/format";
import type { Dependency, DependencyHistory } from "@/lib/types";

/**
 * What you depend on.
 *
 * This page exists because of a specific failure. A Lahore construction
 * company opened the overview and saw that it depended on cement and diesel
 * — not because its dependency list was two items long, but because the
 * panel rendered only the things we happened to hold a price for. Everything
 * else a builder buys was invisible, and there was no way to tell "we have
 * no price for sand" from "we do not think you buy sand".
 *
 * So three rules run through this screen:
 *
 *   **The list and the prices are separate questions.** Every dependency is
 *   shown. A card with no price says so, in words, and still names the unit
 *   a price would be quoted in. Thirty-one rows of which two have charts is
 *   an honest picture of what we know; two rows is not.
 *
 *   **The list belongs to the business.** Ours is a guess from their
 *   industry, labelled as one. They remove what they do not buy and add what
 *   we missed. Removing keeps the row disabled rather than deleting it, so
 *   adding it back restores what we knew.
 *
 *   **Nothing is drawn that was not measured.** Every point on every chart is
 *   a figure printed in an article, with the article behind it. Where there
 *   is nothing, the panel says what it searched for and draws nothing at all.
 */

const RANGE_LABELS: Record<string, string> = {
  "7d": "7 days",
  "30d": "30 days",
  "3m": "3 months",
  "6m": "6 months",
  "1y": "1 year",
};

export default function DependenciesPage() {
  const queryClient = useQueryClient();
  const [range, setRange] = useState("3m");
  const [open, setOpen] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");

  const { data, isLoading, error } = useQuery({
    queryKey: ["dependencies", range],
    queryFn: () => api.dependencies(range),
  });

  const invalidate = () =>
    queryClient.invalidateQueries({ queryKey: ["dependencies"] });

  const toggle = useMutation({
    mutationFn: ({ slug, enabled }: { slug: string; enabled: boolean }) =>
      api.toggleDependency(slug, enabled),
    onSuccess: invalidate,
  });

  const add = useMutation({
    mutationFn: (label: string) => api.addDependency(label),
    onSuccess: () => {
      setDraft("");
      invalidate();
    },
  });

  if (isLoading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-64" />
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 9 }).map((_, index) => (
            <Skeleton key={index} className="h-24" />
          ))}
        </div>
      </div>
    );
  }

  if (error || !data) {
    return (
      <Empty
        title="Could not load your dependencies"
        hint="Reload the page. If it keeps happening the backend is not answering."
      />
    );
  }

  const active = data.items.filter((item) => item.enabled);
  const dismissed = data.items.filter((item) => !item.enabled);
  const materials = active.filter((item) => item.category === "material");
  const running = active.filter((item) => item.category !== "material");
  const priced = active.filter((item) => item.observations > 0).length;

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">What you depend on</h1>
          <p className="mt-1 max-w-prose text-xs text-ink-subtle">
            {data.industryLabel
              ? `Suggested for ${data.industryLabel.toLowerCase()}, then yours to change. `
              : ""}
            {priced} of {active.length} have price history behind them so far — the rest
            are tracked and will fill in as articles naming them come through.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <RangeSwitch ranges={data.ranges} value={range} onChange={setRange} />
          <Button variant={editing ? "primary" : "secondary"} onClick={() => setEditing(!editing)}>
            {editing ? "Done" : "Edit list"}
          </Button>
        </div>
      </header>

      {editing && (
        <Card>
          <CardHeader
            title="Add something you buy"
            hint="Matched against what we already track, so “sariya” finds steel rather than starting a row we have no prices for."
          />
          <CardBody>
            <form
              className="flex flex-wrap gap-2"
              onSubmit={(event) => {
                event.preventDefault();
                if (draft.trim().length >= 2) add.mutate(draft.trim());
              }}
            >
              <input
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                placeholder="Scaffolding, shuttering ply, bitumen…"
                className="min-w-0 flex-1 rounded-md border border-line bg-paper px-3 py-1.5 text-sm outline-none focus:border-olive"
                maxLength={120}
              />
              <Button variant="primary" type="submit" disabled={draft.trim().length < 2 || add.isPending}>
                <Plus className="size-3.5" /> Add
              </Button>
            </form>

            {data.available.length > 0 && (
              <div className="mt-3 border-t border-line pt-3">
                <p className="mb-2 text-xs text-ink-subtle">
                  Common for {data.industryLabel?.toLowerCase() ?? "your industry"}, not on your list:
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {data.available.map((item) => (
                    <button
                      key={item.slug}
                      type="button"
                      onClick={() => add.mutate(item.label)}
                      className="inline-flex items-center gap-1 rounded-sm border border-line px-2 py-1 text-2xs hover:border-olive hover:text-olive-ink"
                    >
                      <Plus className="size-3" /> {item.label}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {dismissed.length > 0 && (
              <div className="mt-3 border-t border-line pt-3">
                <p className="mb-2 text-xs text-ink-subtle">
                  Removed earlier — adding one back restores what we already knew about it:
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {dismissed.map((item) => (
                    <button
                      key={item.slug}
                      type="button"
                      onClick={() => toggle.mutate({ slug: item.slug, enabled: true })}
                      className="inline-flex items-center gap-1 rounded-sm border border-line px-2 py-1 text-2xs text-ink-subtle hover:border-olive hover:text-olive-ink"
                    >
                      <Check className="size-3" /> {item.label}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </CardBody>
        </Card>
      )}

      <Group
        title="Materials and goods"
        hint="What you buy. Click any of them for its price history."
        items={materials}
        editing={editing}
        openSlug={open}
        onOpen={setOpen}
        onRemove={(slug) => toggle.mutate({ slug, enabled: false })}
        range={range}
      />

      <Group
        title="Running costs"
        hint="What it costs to operate, whatever you are building."
        items={running}
        editing={editing}
        openSlug={open}
        onOpen={setOpen}
        onRemove={(slug) => toggle.mutate({ slug, enabled: false })}
        range={range}
      />

      {active.length === 0 && (
        <Empty
          title="Nothing on your list"
          hint="Add what your business buys, and we will watch for prices on each of them."
          action={<Button variant="primary" onClick={() => setEditing(true)}>Edit list</Button>}
        />
      )}
    </div>
  );
}

/* -- the grid -------------------------------------------------------------- */

function Group({
  title,
  hint,
  items,
  editing,
  openSlug,
  onOpen,
  onRemove,
  range,
}: {
  title: string;
  hint: string;
  items: Dependency[];
  editing: boolean;
  openSlug: string | null;
  onOpen: (slug: string | null) => void;
  onRemove: (slug: string) => void;
  range: string;
}) {
  if (items.length === 0) return null;

  return (
    <Card>
      <CardHeader title={title} hint={hint} />
      <CardBody>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {items.map((item) => (
            <DependencyCard
              key={item.slug}
              item={item}
              editing={editing}
              onOpen={() => onOpen(openSlug === item.slug ? null : item.slug)}
              onRemove={() => onRemove(item.slug)}
              expanded={openSlug === item.slug}
            />
          ))}
        </div>

        {openSlug && items.some((item) => item.slug === openSlug) && (
          <HistoryPanel slug={openSlug} range={range} onClose={() => onOpen(null)} />
        )}
      </CardBody>
    </Card>
  );
}

function DependencyCard({
  item,
  editing,
  expanded,
  onOpen,
  onRemove,
}: {
  item: Dependency;
  editing: boolean;
  expanded: boolean;
  onOpen: () => void;
  onRemove: () => void;
}) {
  const has = item.observations > 0;

  return (
    <div
      className={cn(
        "relative rounded-md border p-3 transition-colors",
        expanded ? "border-olive bg-olive/5" : "border-line",
        has ? "cursor-pointer hover:border-olive" : "cursor-pointer hover:border-line-strong"
      )}
      onClick={onOpen}
      role="button"
      // Named explicitly. Without this the accessible name is whatever text
      // the card contains, which in edit mode begins with the remove button's
      // label -- so a screen reader announced every card as "Remove Cement".
      aria-label={`${item.label} — ${has ? "show price history" : "no price collected yet"}`}
      aria-expanded={expanded}
      tabIndex={0}
      onKeyDown={(event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          onOpen();
        }
      }}
    >
      {editing && (
        <button
          type="button"
          aria-label={`Remove ${item.label}`}
          onClick={(event) => {
            event.stopPropagation();
            onRemove();
          }}
          className="absolute right-1.5 top-1.5 rounded-sm p-0.5 text-ink-subtle hover:bg-terracotta/10 hover:text-terracotta-ink"
        >
          <X className="size-3.5" />
        </button>
      )}

      <p className="pr-5 text-sm font-medium">{item.label}</p>

      {has ? (
        <>
          <p className="tabular mt-1 text-lg leading-none font-semibold">
            {item.latestValue !== null ? item.latestValue.toLocaleString() : "—"}
            <span className="ml-1 text-2xs font-normal text-ink-subtle">{item.unit}</span>
          </p>
          <p className="mt-1.5 text-2xs text-ink-subtle">
            {item.observations} {item.observations === 1 ? "reading" : "readings"} collected
          </p>
        </>
      ) : (
        <>
          <p className="mt-1 text-xs text-ink-subtle">No price collected yet</p>
          {item.unit && (
            <p className="mt-1.5 text-2xs text-ink-subtle">
              Would be quoted in {item.unit}
            </p>
          )}
        </>
      )}

      {item.source !== "industry" && (
        <div className="mt-2">
          <Chip tone="neutral">{item.source === "user" ? "You added this" : "From your profile"}</Chip>
        </div>
      )}
    </div>
  );
}

/* -- the detail ------------------------------------------------------------ */

function HistoryPanel({
  slug,
  range,
  onClose,
}: {
  slug: string;
  range: string;
  onClose: () => void;
}) {
  const { data, isLoading, error } = useQuery({
    queryKey: ["dependency", slug, range],
    queryFn: () => api.dependencyHistory(slug, range),
  });

  return (
    <div className="mt-4 rounded-lg border border-line bg-paper-raised p-4">
      {isLoading && <Skeleton className="h-56" />}
      {error && (
        <p className="py-6 text-center text-xs text-ink-subtle">
          Could not load the price history for this.
        </p>
      )}
      {data && <History history={data} onClose={onClose} />}
    </div>
  );
}

function History({
  history,
  onClose,
}: {
  history: DependencyHistory;
  onClose: () => void;
}) {
  const { latest, previous } = history;

  return (
    <>
      <header className="mb-3 flex items-start justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold">{history.label}</h3>
          <p className="mt-0.5 text-2xs text-ink-subtle">
            {RANGE_LABELS[history.rangeKey] ?? history.rangeKey}
            {history.unit ? ` · ${history.unit}` : ""}
          </p>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close"
          className="rounded-sm p-1 text-ink-subtle hover:bg-line/50"
        >
          <X className="size-4" />
        </button>
      </header>

      {!history.hasData ? (
        <div className="rounded-md border border-dashed border-line px-4 py-8 text-center">
          <p className="text-sm font-medium">No price data collected yet</p>
          <p className="mx-auto mt-1.5 max-w-prose text-xs text-ink-subtle">
            Nothing we have collected has printed a price for this. It appears here as
            soon as one does — we do not estimate prices, and we do not draw a chart
            from figures nobody published.
          </p>
          {history.searchedTerms.length > 0 && (
            <p className="mx-auto mt-3 max-w-prose text-2xs text-ink-subtle">
              Searched for: {history.searchedTerms.join(", ")}
            </p>
          )}
        </div>
      ) : (
        <>
          <div className="mb-3 flex flex-wrap items-end gap-x-8 gap-y-3">
            <Figure
              label="Current"
              value={latest ? latest.value.toLocaleString() : "—"}
              unit={history.unit}
              hint={latest ? fullDate(latest.date) : undefined}
            />
            <Figure
              label="Previous"
              value={previous ? previous.value.toLocaleString() : "—"}
              unit={previous ? history.unit : null}
              hint={previous ? fullDate(previous.date) : "No earlier reading"}
            />
            <div>
              <p className="text-2xs font-medium uppercase tracking-[0.07em] text-ink-subtle">
                Change
              </p>
              <p
                className={cn(
                  "tabular mt-1 text-xl leading-none font-semibold",
                  history.direction === "up"
                    ? "text-terracotta-ink"
                    : history.direction === "down"
                      ? "text-olive-ink"
                      : "text-ink-subtle"
                )}
              >
                {history.change !== null ? percent(history.change, true) : "—"}
              </p>
              <p className="mt-1 text-2xs text-ink-subtle">
                {history.change !== null ? "since the previous reading" : "needs two readings"}
              </p>
            </div>
            {history.windowChange !== null && history.points.length > 2 && (
              <div>
                <p className="text-2xs font-medium uppercase tracking-[0.07em] text-ink-subtle">
                  Over this window
                </p>
                <p className="tabular mt-1 text-xl leading-none font-semibold">
                  {percent(history.windowChange, true)}
                </p>
                <p className="mt-1 text-2xs text-ink-subtle">
                  {RANGE_LABELS[history.rangeKey] ?? history.rangeKey}
                </p>
              </div>
            )}
          </div>

          {history.plottable ? (
            <PriceHistoryChart history={history} />
          ) : (
            <p className="rounded-md border border-dashed border-line px-4 py-6 text-center text-xs text-ink-subtle">
              One reading so far. A chart needs two — drawing a single point as a line
              would claim a stability the data does not show.
            </p>
          )}

          <div className="mt-3 border-t border-line pt-3">
            <p className="mb-2 text-2xs font-medium uppercase tracking-[0.07em] text-ink-subtle">
              Where each figure came from
            </p>
            <ul className="space-y-2">
              {[...history.points].reverse().map((point) => (
                <li key={`${point.date}-${point.articleId}`} className="text-xs">
                  <div className="flex flex-wrap items-baseline gap-x-2">
                    <span className="tabular font-medium">
                      {point.value.toLocaleString()} {point.unit ?? history.unit}
                    </span>
                    <span className="text-ink-subtle">{fullDate(point.date)}</span>
                    <a
                      href={`/feed/${point.articleId}`}
                      className="text-olive-ink underline-offset-2 hover:underline"
                      onClick={(event) => event.stopPropagation()}
                    >
                      {point.sourceName || "source"}
                    </a>
                    {point.corroborations > 1 && (
                      <Chip tone="neutral">{point.corroborations} sources agree</Chip>
                    )}
                  </div>
                  {point.evidence && (
                    <p className="mt-0.5 text-2xs text-ink-subtle">“{point.evidence}”</p>
                  )}
                </li>
              ))}
            </ul>
          </div>
        </>
      )}
    </>
  );
}

function Figure({
  label,
  value,
  unit,
  hint,
}: {
  label: string;
  value: string;
  unit: string | null;
  hint?: string;
}) {
  return (
    <div>
      <p className="text-2xs font-medium uppercase tracking-[0.07em] text-ink-subtle">
        {label}
      </p>
      <p className="tabular mt-1 text-xl leading-none font-semibold">
        {value}
        {unit && <span className="ml-1 text-2xs font-normal text-ink-subtle">{unit}</span>}
      </p>
      {hint && <p className="mt-1 text-2xs text-ink-subtle">{hint}</p>}
    </div>
  );
}

function RangeSwitch({
  ranges,
  value,
  onChange,
}: {
  ranges: string[];
  value: string;
  onChange: (next: string) => void;
}) {
  return (
    <div className="inline-flex rounded-md border border-line p-0.5" role="group">
      {ranges.map((key) => (
        <button
          key={key}
          type="button"
          onClick={() => onChange(key)}
          aria-pressed={value === key}
          className={cn(
            "rounded-sm px-2 py-1 text-2xs font-medium transition-colors",
            value === key ? "bg-olive text-paper" : "text-ink-subtle hover:text-ink"
          )}
        >
          {key}
        </button>
      ))}
    </div>
  );
}

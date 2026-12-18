"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ChevronDown, ChevronUp, Package, Plus, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { PriceHistoryChart } from "@/components/charts";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  EvidenceQuote,
  Field,
  Input,
  Kpi,
  PageHeader,
  Segmented,
  SkeletonCard,
  SkeletonKpis,
  useToast,
} from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { figure, fullDate, percent } from "@/lib/format";
import type { Dependency, DependencyHistory } from "@/lib/types";

/**
 * What you buy.
 *
 * Three rules run through this screen:
 *
 *   **The list and the prices are separate questions.** Every dependency
 *   is on the list. The ones with a price lead; the rest are counted on one
 *   line and opened on request, so thirty-one rows of which two have charts
 *   is an honest picture without being thirty-one boxes.
 *
 *   **The list belongs to the business.** Ours is a guess from their
 *   industry, labelled as one. They remove what they do not buy and add
 *   what we missed. Removing keeps the row disabled rather than deleting
 *   it, so adding it back restores what we knew.
 *
 *   **Nothing is drawn that was not measured.** Every point on every chart
 *   is a figure printed in an article, with the article behind it.
 */

const RANGE_LABELS: Record<string, string> = {
  "7d": "7 days",
  "30d": "30 days",
  "3m": "3 months",
  "6m": "6 months",
  "1y": "1 year",
};

export default function BuyingPage() {
  const queryClient = useQueryClient();
  const toast = useToast();
  const [range, setRange] = useState("3m");
  const [open, setOpen] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [showRest, setShowRest] = useState(false);
  const [draft, setDraft] = useState("");

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["dependencies", range],
    queryFn: () => api.dependencies(range),
  });

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["dependencies"] });

  const toggle = useMutation({
    mutationFn: ({ slug, enabled }: { slug: string; enabled: boolean }) =>
      api.toggleDependency(slug, enabled),
    onSuccess: (_result, { enabled }) => {
      toast({ title: enabled ? "Added back" : "Removed", tone: "positive" });
      return invalidate();
    },
  });

  const add = useMutation({
    mutationFn: (name: string) => api.addDependency(name),
    onSuccess: () => {
      setDraft("");
      toast({ title: "Added", tone: "positive" });
      return invalidate();
    },
  });

  if (isLoading) {
    return (
      <div className="space-y-5">
        <PageHeader title="What you buy" />
        <SkeletonKpis count={3} />
        <SkeletonCard lines={4} />
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="space-y-5">
        <PageHeader title="What you buy" />
        <EmptyState
          title="Your list could not be loaded. Try again in a moment."
          action={<Button onClick={() => refetch()}>Try again</Button>}
        />
      </div>
    );
  }

  const active = data.items.filter((item) => item.enabled);
  const dismissed = data.items.filter((item) => !item.enabled);
  const priced = active.filter((item) => item.observations > 0);
  const unpriced = active.filter((item) => item.observations === 0);

  return (
    <div className="space-y-5">
      <PageHeader
        title="What you buy"
        lede={
          data.industryLabel
            ? `Suggested for ${data.industryLabel.toLowerCase()}, then yours to change.`
            : "Yours to change."
        }
        action={
          <div className="flex flex-wrap items-center gap-2">
            <Segmented
              label="Period"
              options={data.ranges.map((key) => ({ value: key, label: RANGE_LABELS[key] ?? key }))}
              value={range}
              onChange={setRange}
            />
            <Button variant={editing ? "primary" : "secondary"} onClick={() => setEditing(!editing)}>
              {editing ? "Done" : "Edit list"}
            </Button>
          </div>
        }
      />

      {editing && (
        <Card>
          <CardHeader
            title="Add something you buy"
            help="Matched against what we already track, so “sariya” finds steel rather than starting a row we have no prices for."
          />
          <CardBody className="space-y-4">
            <form
              className="flex flex-wrap items-end gap-2"
              onSubmit={(event) => {
                event.preventDefault();
                if (draft.trim().length >= 2) add.mutate(draft.trim());
              }}
            >
              <Field label="Something you buy" className="min-w-[14rem] flex-1">
                <Input
                  value={draft}
                  onChange={(event) => setDraft(event.target.value)}
                  placeholder="Scaffolding, shuttering ply, bitumen"
                  maxLength={120}
                />
              </Field>
              <Button
                variant="primary"
                type="submit"
                disabled={draft.trim().length < 2}
                loading={add.isPending}
              >
                <Plus className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" /> Add
              </Button>
            </form>

            {data.available.length > 0 && (
              <div className="border-t border-border pt-3">
                <p className="mb-2 text-small text-text-subtle">
                  Common for {data.industryLabel?.toLowerCase() ?? "your industry"}, not on your list:
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {data.available.map((item) => (
                    <Button key={item.slug} size="sm" onClick={() => add.mutate(item.label)}>
                      <Plus className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" /> {item.label}
                    </Button>
                  ))}
                </div>
              </div>
            )}

            {dismissed.length > 0 && (
              <div className="border-t border-border pt-3">
                <p className="mb-2 text-small text-text-subtle">
                  Removed earlier. Adding one back restores what we already knew about it:
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {dismissed.map((item) => (
                    <Button
                      key={item.slug}
                      size="sm"
                      variant="ghost"
                      onClick={() => toggle.mutate({ slug: item.slug, enabled: true })}
                    >
                      <Check className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" /> {item.label}
                    </Button>
                  ))}
                </div>
              </div>
            )}
          </CardBody>
        </Card>
      )}

      {active.length === 0 ? (
        <EmptyState
          icon={Package}
          title="Nothing on your list yet. Add what your business buys and we will watch for prices on each."
          action={
            <Button variant="primary" onClick={() => setEditing(true)}>
              Edit list
            </Button>
          }
        />
      ) : (
        <>
          {/* ------------------------------------------------ with prices */}
          {priced.length > 0 ? (
            <Card>
              <CardHeader
                title="With price history"
                hint={`${priced.length} of ${active.length}`}
                help="Figures printed in an article and checked against its text. Click one for its history."
              />
              <CardBody>
                <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-4">
                  {priced.map((item) => (
                    <DependencyTile
                      key={item.slug}
                      item={item}
                      editing={editing}
                      expanded={open === item.slug}
                      onOpen={() => setOpen(open === item.slug ? null : item.slug)}
                      onRemove={() => toggle.mutate({ slug: item.slug, enabled: false })}
                    />
                  ))}
                </div>
                {open && priced.some((item) => item.slug === open) && (
                  <HistoryPanel slug={open} range={range} onClose={() => setOpen(null)} />
                )}
              </CardBody>
            </Card>
          ) : (
            <p className="text-body text-text-muted">
              No prices collected yet for anything on your list. They fill in as articles naming them
              come through.
            </p>
          )}

          {/* ------------------------------------------------- the rest */}
          {unpriced.length > 0 && (
            <div>
              <button
                type="button"
                onClick={() => setShowRest(!showRest)}
                aria-expanded={showRest}
                className="inline-flex min-h-10 items-center gap-1.5 text-body text-text-muted hover:text-text"
              >
                {unpriced.length} more tracked, no prices yet
                {showRest ? (
                  <ChevronUp className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
                ) : (
                  <ChevronDown className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
                )}
              </button>
              {showRest && (
                <Card className="mt-2">
                  <CardBody className="py-1">
                    <ul className="divide-y divide-border">
                      {unpriced.map((item) => (
                        <li
                          key={item.slug}
                          className="flex items-center justify-between gap-3 py-2 text-body"
                        >
                          <span className="min-w-0">
                            <span className="font-medium">{item.label}</span>
                            {item.unit && (
                              <span className="ms-2 text-small text-text-subtle">quoted in {item.unit}</span>
                            )}
                            {item.source !== "industry" && (
                              <Badge className="ms-2">
                                {item.source === "user" ? "You added this" : "From your profile"}
                              </Badge>
                            )}
                          </span>
                          {editing && (
                            <Button
                              size="sm"
                              variant="ghost"
                              aria-label={`Remove ${item.label}`}
                              onClick={() => toggle.mutate({ slug: item.slug, enabled: false })}
                            >
                              <X className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
                            </Button>
                          )}
                        </li>
                      ))}
                    </ul>
                  </CardBody>
                </Card>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}

/* -- one tile ------------------------------------------------------------- */

function DependencyTile({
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
  return (
    <div className="relative">
      <button
        type="button"
        onClick={onOpen}
        aria-expanded={expanded}
        aria-label={`${item.label}: show price history`}
        className={cn(
          "block w-full rounded-control border p-3 text-start transition-colors duration-150",
          expanded ? "border-primary bg-sunken" : "border-border hover:bg-sunken"
        )}
      >
        <p className="pe-6 text-body font-medium">{item.label}</p>
        <p className="tabular mt-1 text-h3 font-semibold">
          {figure(item.latestValue)}
          {item.unit && <span className="ms-1 text-small font-normal text-text-subtle">{item.unit}</span>}
        </p>
        <p className="mt-1 text-small text-text-subtle">
          {item.observations} {item.observations === 1 ? "reading" : "readings"}
        </p>
        {item.source !== "industry" && (
          <div className="mt-2">
            <Badge>{item.source === "user" ? "You added this" : "From your profile"}</Badge>
          </div>
        )}
      </button>
      {editing && (
        <button
          type="button"
          aria-label={`Remove ${item.label}`}
          onClick={onRemove}
          className="absolute end-1 top-1 grid h-8 w-8 place-items-center rounded-control text-text-subtle hover:bg-negative-soft hover:text-negative-text"
        >
          <X className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
        </button>
      )}
    </div>
  );
}

/* -- the detail ------------------------------------------------------------ */

function HistoryPanel({ slug, range, onClose }: { slug: string; range: string; onClose: () => void }) {
  const { data, isLoading, error } = useQuery({
    queryKey: ["dependency", slug, range],
    queryFn: () => api.dependencyHistory(slug, range),
  });

  return (
    <div className="mt-4 rounded-card border border-border bg-sunken p-4">
      {isLoading && <SkeletonCard lines={4} />}
      {error && (
        <p className="py-6 text-center text-body text-text-subtle">
          The price history could not be loaded.
        </p>
      )}
      {data && <History history={data} onClose={onClose} />}
    </div>
  );
}

function History({ history, onClose }: { history: DependencyHistory; onClose: () => void }) {
  const { latest, previous } = history;

  return (
    <>
      <header className="mb-3 flex items-start justify-between gap-3">
        <div>
          <h3 className="text-h3 font-semibold">{history.label}</h3>
          <p className="mt-0.5 text-small text-text-subtle">
            {RANGE_LABELS[history.rangeKey] ?? history.rangeKey}
            {history.unit ? ` · ${history.unit}` : ""}
          </p>
        </div>
        <Button variant="ghost" size="sm" aria-label="Close" onClick={onClose}>
          <X className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
        </Button>
      </header>

      {!history.hasData ? (
        <p className="text-body text-text-muted">
          Nothing we have collected has printed a price for this. It appears here as soon as one
          does; we do not estimate prices.
          {history.searchedTerms.length > 0 && (
            <span className="block text-small text-text-subtle">
              Searched for: {history.searchedTerms.join(", ")}
            </span>
          )}
        </p>
      ) : (
        <>
          <div className="mb-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Kpi
              label="Current"
              value={latest ? figure(latest.value, history.unit) : undefined}
              caption={latest ? fullDate(latest.date) : "No reading yet"}
            />
            <Kpi
              label="Previous"
              value={previous ? figure(previous.value, history.unit) : undefined}
              caption={previous ? fullDate(previous.date) : "No earlier reading"}
            />
            <Kpi
              label="Change"
              value={history.change !== null ? percent(history.change, true) : undefined}
              caption={history.change !== null ? "since the previous reading" : "Needs two readings"}
              tone={
                history.direction === "up"
                  ? "negative"
                  : history.direction === "down"
                    ? "positive"
                    : "neutral"
              }
            />
            {history.windowChange !== null && history.points.length > 2 && (
              <Kpi
                label="Over this window"
                value={percent(history.windowChange, true)}
                caption={RANGE_LABELS[history.rangeKey] ?? history.rangeKey}
              />
            )}
          </div>

          {history.plottable ? (
            <PriceHistoryChart history={history} />
          ) : (
            <p className="rounded-control border border-dashed border-border px-4 py-6 text-center text-small text-text-subtle">
              One reading so far. A chart needs two.
            </p>
          )}

          <div className="mt-3 border-t border-border pt-3">
            <p className="mb-2 text-overline font-semibold tracking-[0.06em] text-text-subtle uppercase">
              Where each figure came from
            </p>
            <ul className="space-y-2">
              {[...history.points].reverse().map((point) => (
                <li key={`${point.date}-${point.articleId}`} className="text-small">
                  <div className="flex flex-wrap items-baseline gap-x-2">
                    <span className="tabular font-medium text-text">
                      {figure(point.value, point.unit ?? history.unit)}
                    </span>
                    <span className="text-text-subtle">{fullDate(point.date)}</span>
                    <Link href={`/feed/${point.articleId}`} className="underline-offset-2 hover:underline">
                      {point.sourceName || "Source"}
                    </Link>
                    {point.corroborations > 1 && (
                      <Badge>{`${point.corroborations} sources agree`}</Badge>
                    )}
                  </div>
                  {point.evidence && <EvidenceQuote className="mt-1" quote={point.evidence} />}
                </li>
              ))}
            </ul>
          </div>
        </>
      )}
    </>
  );
}

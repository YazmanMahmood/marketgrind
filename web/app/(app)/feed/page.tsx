"use client";

import { useQuery } from "@tanstack/react-query";
import { Search, X } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { EventCard } from "@/components/event-card";
import {
  Button,
  Card,
  CardBody,
  Empty,
  PageHeader,
  Segmented,
  Skeleton,
} from "@/components/ui/primitives";
import { api, type FeedFilters } from "@/lib/api";
import { cn } from "@/lib/cn";
import { titleCase } from "@/lib/format";

const TOPICS = [
  "fuel", "exchange_rate", "interest_rate_sbp", "tax_fbr", "import_duty_customs",
  "commodity_prices", "energy_tariffs", "supply_disruption", "road_closure_protest",
  "regulation_secp", "stock_market_psx", "tenders",
];

const PAGE = 25;

const URGENCY: Array<{ value: string; label: string }> = [
  { value: "", label: "Any urgency" },
  { value: "high", label: "Urgent" },
  { value: "medium", label: "Medium" },
  { value: "low", label: "Low" },
];

/**
 * The intelligence feed: everything that reached this business, filterable.
 *
 * The filters live in the URL. A filtered view can be sent to a colleague,
 * survives a refresh, and is where the overview's tiles and topic bars land
 * when clicked — `/feed?topic=fuel` is a page, not a state. The URL is the
 * only copy: reading it back on every render means there is nothing to
 * keep in step.
 *
 * `useSearchParams` needs a Suspense boundary above it for the static
 * build, which is what the wrapper at the bottom provides.
 */
function Feed() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();

  const filters: FeedFilters = {
    limit: PAGE,
    offset: Math.max(0, (Number(params.get("page") ?? "1") - 1) * PAGE),
    q: params.get("q") || undefined,
    topic: params.get("topic") || undefined,
    urgency: params.get("urgency") || undefined,
    unread: params.get("unread") === "1" || undefined,
    saved: params.get("saved") === "1" || undefined,
  };
  const page = filters.offset! / PAGE + 1;
  const active = Boolean(filters.q || filters.topic || filters.urgency || filters.unread || filters.saved);

  // The box keeps its own draft so typing does not fire a request per
  // keystroke; submitting writes it to the URL like every other filter.
  const [draft, setDraft] = useState(filters.q ?? "");

  const { data, isLoading, error } = useQuery({
    queryKey: ["feed", filters],
    queryFn: () => api.feed(filters),
  });

  function update(patch: Record<string, string | number | boolean | undefined>) {
    const next = new URLSearchParams(params.toString());
    for (const [key, value] of Object.entries(patch)) {
      if (value === undefined || value === "" || value === false) next.delete(key);
      else next.set(key, value === true ? "1" : String(value));
    }
    // Any change to what is being asked for starts again from the first page.
    if (!("page" in patch)) next.delete("page");
    const query = next.toString();
    router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Intelligence feed"
        lede="Everything that reached your business, newest first. Each item says why."
      />

      <Card>
        <CardBody className="flex flex-wrap items-center gap-2">
          <form
            onSubmit={(formEvent) => {
              formEvent.preventDefault();
              update({ q: draft.trim() || undefined });
            }}
            className="flex min-w-[14rem] flex-1 items-center gap-2 rounded-md border border-line px-2.5 py-1.5 focus-within:border-line-strong"
          >
            <Search className="h-3.5 w-3.5 shrink-0 text-ink-subtle" aria-hidden="true" />
            <input
              value={draft}
              onChange={(inputEvent) => setDraft(inputEvent.target.value)}
              placeholder="Search headlines and summaries"
              aria-label="Search"
              className="w-full bg-transparent text-sm outline-none placeholder:text-ink-subtle"
            />
            {draft && (
              <button
                type="button"
                aria-label="Clear search"
                onClick={() => {
                  setDraft("");
                  update({ q: undefined });
                }}
                className="text-ink-subtle hover:text-ink"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </form>

          <select
            value={filters.topic ?? ""}
            onChange={(selectEvent) => update({ topic: selectEvent.target.value || undefined })}
            aria-label="Topic"
            className="rounded-md border border-line px-2.5 py-1.5 text-sm"
          >
            <option value="">All topics</option>
            {TOPICS.map((topic) => (
              <option key={topic} value={topic}>
                {titleCase(topic)}
              </option>
            ))}
          </select>

          <Segmented
            label="Urgency"
            options={URGENCY}
            value={filters.urgency ?? ""}
            onChange={(value) => update({ urgency: value || undefined })}
          />

          <Toggle on={Boolean(filters.unread)} onClick={() => update({ unread: !filters.unread })}>
            Unread
          </Toggle>
          <Toggle on={Boolean(filters.saved)} onClick={() => update({ saved: !filters.saved })}>
            Saved
          </Toggle>

          {active && (
            <button
              type="button"
              onClick={() => {
                setDraft("");
                router.replace(pathname, { scroll: false });
              }}
              className="text-xs text-ink-subtle underline-offset-2 hover:text-ink hover:underline"
            >
              Clear filters
            </button>
          )}
        </CardBody>
      </Card>

      {isLoading ? (
        <Skeleton className="h-96" />
      ) : error ? (
        <Empty title="Could not load the feed." hint={(error as Error).message} />
      ) : !data || data.items.length === 0 ? (
        <Empty
          title={active ? "Nothing matches these filters." : "Nothing yet."}
          hint={
            active
              ? "Try widening them, or clear them to see everything that reached you."
              : "Nothing has reached your business yet. Review what you watch in your business profile."
          }
          action={
            active ? (
              <Button
                variant="secondary"
                onClick={() => {
                  // The search box keeps its own draft, so clearing the URL
                  // without it would leave the query that found nothing
                  // sitting in the box above an unfiltered list.
                  setDraft("");
                  router.replace(pathname);
                }}
              >
                Clear filters
              </Button>
            ) : undefined
          }
        />
      ) : (
        <>
          <Card>
            <CardBody className="py-0">
              {data.items.map((marketEvent) => (
                <EventCard key={marketEvent.id} event={marketEvent} />
              ))}
            </CardBody>
          </Card>

          <div className="flex items-center justify-between text-sm">
            <Button
              variant="secondary"
              disabled={page <= 1}
              onClick={() => update({ page: page - 1 > 1 ? page - 1 : undefined })}
            >
              Newer
            </Button>
            <span className="tabular text-xs text-ink-subtle">
              {data.offset + 1}–{Math.min(data.offset + data.limit, data.total)} of {data.total}
            </span>
            <Button
              variant="secondary"
              disabled={data.offset + data.limit >= data.total}
              onClick={() => update({ page: page + 1 })}
            >
              Older
            </Button>
          </div>
        </>
      )}
    </div>
  );
}

function Toggle({
  on,
  onClick,
  children,
}: {
  on: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      aria-pressed={on}
      onClick={onClick}
      className={cn(
        "rounded-md border px-2.5 py-1 text-xs font-medium transition-colors",
        on
          ? "border-charcoal bg-charcoal text-ivory"
          : "border-line text-ink-muted hover:text-ink"
      )}
    >
      {children}
    </button>
  );
}

export default function FeedPage() {
  return (
    <Suspense fallback={<Skeleton className="h-96" />}>
      <Feed />
    </Suspense>
  );
}

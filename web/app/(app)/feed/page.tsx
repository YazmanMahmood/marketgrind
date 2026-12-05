"use client";

import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { useState } from "react";

import { EventCard } from "@/components/event-card";
import { Button, Card, CardBody, Empty, Skeleton } from "@/components/ui/primitives";
import { api, type FeedFilters } from "@/lib/api";
import { titleCase } from "@/lib/format";

const TOPICS = [
  "fuel", "exchange_rate", "interest_rate_sbp", "tax_fbr", "import_duty_customs",
  "commodity_prices", "energy_tariffs", "supply_disruption", "road_closure_protest",
  "regulation_secp", "stock_market_psx", "tenders",
];

/**
 * The intelligence feed: everything that reached this business, filterable.
 *
 * Filters live in component state rather than the URL for now. That is a
 * deliberate limitation and not a good one — a filtered view should be
 * shareable and survive a refresh — but it is honest about what is built, and
 * moving them to search params later changes nothing else on this page.
 */
export default function FeedPage() {
  const [filters, setFilters] = useState<FeedFilters>({ limit: 25, offset: 0 });
  const [search, setSearch] = useState("");

  const { data, isLoading, error } = useQuery({
    queryKey: ["feed", filters],
    queryFn: () => api.feed(filters),
  });

  function update(patch: FeedFilters) {
    setFilters((previous) => ({ ...previous, ...patch, offset: 0 }));
  }

  return (
    <div className="space-y-5">
      <header>
        <h1 className="text-xl font-semibold tracking-tight">Intelligence feed</h1>
        <p className="mt-1 text-sm text-ink-muted">
          Everything that reached your business, newest first. Each item says why.
        </p>
      </header>

      <Card>
        <CardBody className="flex flex-wrap items-center gap-2">
          <form
            onSubmit={(formEvent) => {
              formEvent.preventDefault();
              update({ q: search || undefined });
            }}
            className="flex min-w-[14rem] flex-1 items-center gap-2 rounded-md border border-line px-2.5 py-1.5"
          >
            <Search className="h-3.5 w-3.5 text-ink-subtle" />
            <input
              value={search}
              onChange={(inputEvent) => setSearch(inputEvent.target.value)}
              placeholder="Search headlines and summaries"
              className="w-full bg-transparent text-sm outline-none placeholder:text-ink-subtle"
            />
          </form>

          <select
            value={filters.topic ?? ""}
            onChange={(selectEvent) => update({ topic: selectEvent.target.value || undefined })}
            className="rounded-md border border-line bg-paper px-2.5 py-1.5 text-sm"
          >
            <option value="">All topics</option>
            {TOPICS.map((topic) => (
              <option key={topic} value={topic}>
                {titleCase(topic)}
              </option>
            ))}
          </select>

          <select
            value={filters.urgency ?? ""}
            onChange={(selectEvent) => update({ urgency: selectEvent.target.value || undefined })}
            className="rounded-md border border-line bg-paper px-2.5 py-1.5 text-sm"
          >
            <option value="">Any urgency</option>
            <option value="high">Urgent</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>

          <Button
            variant={filters.unread ? "primary" : "secondary"}
            onClick={() => update({ unread: !filters.unread })}
          >
            Unread
          </Button>
          <Button
            variant={filters.saved ? "primary" : "secondary"}
            onClick={() => update({ saved: !filters.saved })}
          >
            Saved
          </Button>
        </CardBody>
      </Card>

      {isLoading ? (
        <Skeleton className="h-96" />
      ) : error ? (
        <Empty title="Could not load the feed." hint={(error as Error).message} />
      ) : !data || data.items.length === 0 ? (
        <Empty
          title="Nothing matches."
          hint="Try widening the filters, or review what you watch in your business profile."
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
              disabled={data.offset === 0}
              onClick={() =>
                setFilters((previous) => ({
                  ...previous,
                  offset: Math.max(0, (previous.offset ?? 0) - (previous.limit ?? 25)),
                }))
              }
            >
              Newer
            </Button>
            <span className="tabular text-xs text-ink-subtle">
              {data.offset + 1}–{Math.min(data.offset + data.limit, data.total)} of {data.total}
            </span>
            <Button
              variant="secondary"
              disabled={data.offset + data.limit >= data.total}
              onClick={() =>
                setFilters((previous) => ({
                  ...previous,
                  offset: (previous.offset ?? 0) + (previous.limit ?? 25),
                }))
              }
            >
              Older
            </Button>
          </div>
        </>
      )}
    </div>
  );
}

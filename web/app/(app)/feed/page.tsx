"use client";

import { ExportLink } from "@/components/export-link";
import { Freshness } from "@/components/freshness";
import {
  type InfiniteData,
  useInfiniteQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { Search, X } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { EventCard } from "@/components/event-card";
import { SavedSearches } from "@/components/saved-searches";
import {
  Button,
  Card,
  CardBody,
  EmptyState,
  NewDivider,
  PageHeader,
  dividerIndex,
  Segmented,
  SkeletonRows,
  useToast,
} from "@/components/ui/primitives";
import { api, type FeedFilters } from "@/lib/api";
import type { Feed } from "@/lib/types";
import { cn } from "@/lib/cn";
import { label } from "@/lib/format";
import { useShortcuts } from "@/lib/shortcuts";

const TOPICS = [
  "fuel",
  "exchange_rate",
  "interest_rate_sbp",
  "tax_fbr",
  "import_duty_customs",
  "commodity_prices",
  "energy_tariffs",
  "supply_disruption",
  "road_closure_protest",
  "regulation_secp",
  "stock_market_psx",
  "tenders",
];

const PAGE = 25;

const URGENCY: Array<{ value: string; label: string }> = [
  { value: "", label: "Any urgency" },
  { value: "high", label: "Urgent" },
  { value: "medium", label: "Medium" },
  { value: "low", label: "Low" },
];

/**
 * The feed: everything that reached this business, filterable.
 *
 * The filters live in the URL. A filtered view can be sent to a colleague,
 * survives a refresh, and is where Today's tiles and topic bars land when
 * clicked: `/feed?topic=fuel` is a page, not a state. The URL is the only
 * copy; reading it back on every render means there is nothing to keep in
 * step.
 *
 * The list grows with "Load more" rather than paging: a reader scanning
 * the week should not lose their place to a page boundary. Each load asks
 * for the next slice at the offset the last one ended at.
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
    q: params.get("q") || undefined,
    topic: params.get("topic") || undefined,
    urgency: params.get("urgency") || undefined,
    unread: params.get("unread") === "1" || undefined,
    saved: params.get("saved") === "1" || undefined,
  };
  const active = Boolean(
    filters.q ||
    filters.topic ||
    filters.urgency ||
    filters.unread ||
    filters.saved,
  );

  // The box keeps its own draft so typing does not fire a request per
  // keystroke; submitting writes it to the URL like every other filter.
  const [draft, setDraft] = useState(filters.q ?? "");

  const feed = useInfiniteQuery({
    queryKey: ["feed", filters],
    queryFn: ({ pageParam }) => api.feed({ ...filters, offset: pageParam }),
    initialPageParam: 0,
    getNextPageParam: (last) =>
      last.offset + last.limit < last.total
        ? last.offset + last.limit
        : undefined,
  });

  function update(patch: Record<string, string | boolean | undefined>) {
    const next = new URLSearchParams(params.toString());
    for (const [key, value] of Object.entries(patch)) {
      if (value === undefined || value === "" || value === false)
        next.delete(key);
      else next.set(key, value === true ? "1" : String(value));
    }
    const query = next.toString();
    router.replace(query ? `${pathname}?${query}` : pathname, {
      scroll: false,
    });
  }

  function clear() {
    // The search box keeps its own draft, so clearing the URL without it
    // would leave the query that found nothing sitting in the box above an
    // unfiltered list.
    setDraft("");
    router.replace(pathname);
  }

  const items = feed.data?.pages.flatMap((page) => page.items) ?? [];
  const total = feed.data?.pages[0]?.total ?? 0;
  const divider = dividerIndex(items);

  // j and k walk the rows by moving focus, so Enter opens the focused one
  // with no extra code and a screen reader announces each as it arrives.
  // s saves or unsaves whichever row has focus.
  const queryClient = useQueryClient();
  const toast = useToast();
  function step(by: number) {
    const all = Array.from(
      document.querySelectorAll<HTMLElement>("[data-row-id]"),
    );
    if (all.length === 0) return;
    const at = all.indexOf(document.activeElement as HTMLElement);
    const next =
      at === -1 ? all[0] : all[Math.min(Math.max(at + by, 0), all.length - 1)];
    next.focus();
    next.scrollIntoView({ block: "nearest" });
  }
  async function toggleFocused() {
    const focused = (
      document.activeElement as HTMLElement | null
    )?.closest<HTMLElement>("[data-row-id]");
    const id = Number(focused?.dataset.rowId);
    if (!id) return;
    const wasSaved = items.find((item) => item.id === id)?.saved ?? false;
    // Optimistic: the row shows its new state before the server answers,
    // and goes back if the server refuses.
    const flip = (saved: boolean) =>
      queryClient.setQueriesData<InfiniteData<Feed>>(
        { queryKey: ["feed", filters] },
        (data) =>
          data
            ? {
                ...data,
                pages: data.pages.map((page) => ({
                  ...page,
                  items: page.items.map((item) =>
                    item.id === id ? { ...item, saved } : item,
                  ),
                })),
              }
            : data,
      );
    flip(!wasSaved);
    try {
      await api.toggleSave(id);
      toast({
        title: wasSaved ? "Removed from saved." : "Saved.",
        tone: "positive",
        action: {
          label: "Undo",
          onClick: () => {
            flip(wasSaved);
            void api
              .toggleSave(id)
              .finally(() =>
                queryClient.invalidateQueries({ queryKey: ["feed"] }),
              );
          },
        },
      });
    } catch {
      flip(wasSaved);
      toast({ title: "That did not save. Try again.", tone: "negative" });
    }
  }
  function expandFocused() {
    const focused = (
      document.activeElement as HTMLElement | null
    )?.closest<HTMLElement>("[data-feed-item]");
    focused?.querySelector<HTMLButtonElement>("[data-expand-toggle]")?.click();
  }
  useShortcuts({
    j: () => step(1),
    k: () => step(-1),
    o: expandFocused,
    s: () => void toggleFocused(),
  });

  return (
    <div className="space-y-5">
      <PageHeader
        title="Feed"
        lede="Everything that reached you, newest first."
        action={
          <div className="flex flex-wrap items-center gap-3">
            <Freshness kind="feedUpdatedAt" />
            <ExportLink kind="feed" />
          </div>
        }
      />

      <div className="flex flex-wrap items-center gap-2">
        <form
          onSubmit={(formEvent) => {
            formEvent.preventDefault();
            update({ q: draft.trim() || undefined });
          }}
          className="flex h-9 min-w-[14rem] flex-1 items-center gap-2 rounded-control border border-border-control bg-sunken px-2.5 focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-focus pointer-coarse:h-10"
        >
          <Search
            className="h-4 w-4 shrink-0 text-text-subtle"
            strokeWidth={1.75}
            aria-hidden="true"
          />
          <input
            value={draft}
            onChange={(inputEvent) => setDraft(inputEvent.target.value)}
            placeholder="Search headlines and summaries"
            aria-label="Search"
            className="w-full bg-transparent text-body outline-none placeholder:text-text-subtle"
          />
          {draft && (
            <button
              type="button"
              aria-label="Clear search"
              onClick={() => {
                setDraft("");
                update({ q: undefined });
              }}
              className="-me-1 grid h-8 w-8 place-items-center rounded-control text-text-subtle hover:text-text"
            >
              <X className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
            </button>
          )}
        </form>

        <select
          value={filters.topic ?? ""}
          onChange={(selectEvent) =>
            update({ topic: selectEvent.target.value || undefined })
          }
          aria-label="Topic"
          className="h-9 rounded-control border border-border-control bg-sunken px-2.5 text-body pointer-coarse:h-10"
        >
          <option value="">All topics</option>
          {TOPICS.map((topic) => (
            <option key={topic} value={topic}>
              {label(topic)}
            </option>
          ))}
        </select>

        <Segmented
          label="Urgency"
          options={URGENCY}
          value={filters.urgency ?? ""}
          onChange={(value) => update({ urgency: value || undefined })}
        />

        <Toggle
          on={Boolean(filters.unread)}
          onClick={() => update({ unread: !filters.unread })}
        >
          Unread
        </Toggle>
        <Toggle
          on={Boolean(filters.saved)}
          onClick={() => update({ saved: !filters.saved })}
        >
          Saved
        </Toggle>

        {active && (
          <Button variant="ghost" size="sm" onClick={clear}>
            Clear filters
          </Button>
        )}
      </div>

      <SavedSearches
        query={filters.q}
        filters={
          Object.fromEntries(
            Object.entries({
              topic: filters.topic,
              urgency: filters.urgency,
              unread: filters.unread ? "1" : undefined,
              saved: filters.saved ? "1" : undefined,
            }).filter(([, value]) => Boolean(value)),
          ) as Record<string, string>
        }
        active={active}
      />

      {feed.isLoading ? (
        <Card>
          <CardBody>
            <SkeletonRows rows={8} />
          </CardBody>
        </Card>
      ) : feed.error ? (
        <EmptyState
          title="The feed could not be loaded. Try again in a moment."
          action={<Button onClick={() => feed.refetch()}>Try again</Button>}
        />
      ) : items.length === 0 ? (
        <EmptyState
          icon={Search}
          title={
            active
              ? "Nothing matches these filters."
              : "Nothing has reached your business yet. Review what you watch in your business profile."
          }
          action={
            active ? <Button onClick={clear}>Clear filters</Button> : undefined
          }
        />
      ) : (
        <>
          <Card>
            <CardBody className="py-1">
              {items.map((marketEvent, index) => (
                <div key={marketEvent.id}>
                  {index === divider && <NewDivider count={divider} />}
                  <EventCard event={marketEvent} expandable />
                </div>
              ))}
            </CardBody>
          </Card>

          <div className="flex items-center justify-between gap-4">
            <span className="tabular text-small text-text-subtle">
              {items.length} of {total}
            </span>
            {feed.hasNextPage && (
              <Button
                onClick={() => feed.fetchNextPage()}
                loading={feed.isFetchingNextPage}
              >
                Load more
              </Button>
            )}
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
        "h-9 rounded-control border px-2.5 text-small font-medium transition-colors duration-150 pointer-coarse:h-10",
        on
          ? "border-primary bg-primary text-on-primary"
          : "border-border bg-surface text-text-muted hover:text-text",
      )}
    >
      {children}
    </button>
  );
}

export default function FeedPage() {
  return (
    <Suspense fallback={<SkeletonRows rows={8} />}>
      <Feed />
    </Suspense>
  );
}

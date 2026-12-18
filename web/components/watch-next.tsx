"use client";

import { ExternalLink } from "lucide-react";

import { EmptyState } from "@/components/ui/primitives";
import { safeHttpUrl, shortDate } from "@/lib/format";
import type { CalendarAnswer } from "@/lib/types";

/**
 * What to watch next: dated events from official calendars, each with the
 * page it was read from. Nothing here is a forecast. A market we hold no
 * calendar for is named, so an empty fortnight is not read as a quiet one.
 */
export function WatchNextList({ data, compact = false }: { data: CalendarAnswer; compact?: boolean }) {
  const missing = data.marketsWithoutCalendar;
  return (
    <div>
      {data.items.length === 0 ? (
        <EmptyState
          title={`Nothing scheduled in the next ${data.days} days on the official calendars we hold.`}
        />
      ) : (
        <ol className="divide-y divide-border">
          {data.items.slice(0, compact ? 5 : undefined).map((event) => (
            <li key={`${event.date}-${event.country}-${event.title}`} className="flex gap-3 py-2.5">
              <span className="tabular w-14 shrink-0 text-small font-semibold text-text">
                {shortDate(event.date)}
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-body text-text">{event.title}</span>
                <span className="mt-0.5 block text-small text-text-subtle">
                  {event.kindLabel} · {event.country} ·{" "}
                  {safeHttpUrl(event.sourceUrl) ? (
                    <a
                      href={safeHttpUrl(event.sourceUrl)}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-0.5 underline underline-offset-2 hover:text-text"
                    >
                      {event.sourceName}
                      <ExternalLink className="h-3 w-3" strokeWidth={1.75} aria-hidden="true" />
                      <span className="sr-only"> (opens the official source)</span>
                    </a>
                  ) : (
                    event.sourceName
                  )}
                </span>
                {!compact && event.note && <span className="mt-0.5 block text-small text-text-muted">{event.note}</span>}
              </span>
            </li>
          ))}
        </ol>
      )}
      {missing.length > 0 && (
        <p className="mt-2 text-min text-text-subtle">
          Not available in {missing.join(", ")} yet: we hold no official calendar for{" "}
          {missing.length === 1 ? "that market" : "those markets"}.
        </p>
      )}
    </div>
  );
}

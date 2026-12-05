"use client";

import Link from "next/link";

import { Chip } from "@/components/ui/primitives";
import { ago, isSaving, percent, range, titleCase } from "@/lib/format";
import type { MarketEvent } from "@/lib/types";

/**
 * One development, as every list in the product shows it.
 *
 * Four things always appear: what happened, why it reached this reader, what
 * it may cost as a share of their monthly cost, and where it came from. The
 * impact is a range and never a midpoint; an unpriced event says so with the
 * reason rather than showing nothing.
 */
export function EventCard({ event }: { event: MarketEvent }) {
  const impact = event.impact;
  const priced = impact?.estimated && impact.pctLow !== null;
  const saving = priced && isSaving(impact!.pctLow, impact!.pctHigh);

  return (
    <article className="border-b border-line py-3.5 last:border-b-0">
      <div className="flex flex-wrap items-center gap-2 text-2xs text-ink-subtle">
        {event.urgency === "high" && <Chip tone="cost">urgent</Chip>}
        {event.topic && <Chip>{titleCase(event.topic)}</Chip>}
        <span>{event.source?.name}</span>
        <span aria-hidden="true">·</span>
        <time dateTime={event.publishedAt ?? undefined}>{ago(event.publishedAt)}</time>
      </div>

      <h3 className="mt-1.5 text-sm leading-snug font-medium">
        <Link href={`/feed/${event.id}`} className="hover:underline">
          {event.title}
        </Link>
      </h3>

      {event.summary && (
        <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-ink-muted">
          {event.summary}
        </p>
      )}

      <div className="mt-2.5 flex flex-wrap items-baseline justify-between gap-2">
        <span className="text-2xs text-ink-subtle">{event.why}</span>
        {priced ? (
          <span
            className={`tabular text-xs font-semibold whitespace-nowrap ${
              saving ? "text-olive-ink" : "text-terracotta-ink"
            }`}
          >
            {saving ? "saves " : ""}
            {range(impact!.pctLow, impact!.pctHigh, percent)} of monthly cost
          </span>
        ) : impact && !impact.estimated ? (
          <span className="text-2xs text-ink-subtle">Not priced</span>
        ) : null}
      </div>
    </article>
  );
}

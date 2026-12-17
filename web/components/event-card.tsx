"use client";

import Link from "next/link";

import { cn } from "@/lib/cn";
import { ago, isSaving, percent, range, titleCase } from "@/lib/format";
import type { MarketEvent } from "@/lib/types";

/**
 * One development, as every list in the product shows it.
 *
 * A row, not a card: a dot that says how urgent, the headline, one quiet
 * line underneath that says where it came from and why it reached this
 * reader, and the cost on the right where a figure belongs. The summary is
 * shown only where the reader is reading (the feed), not where they are
 * scanning (the overview): `compact` drops it.
 *
 * The impact is a range and never a midpoint. An unpriced event says
 * nothing rather than "not priced" on every row -- the absence of a figure
 * is the message, and a page that repeats it twenty times is shouting.
 */
export function EventCard({ event, compact = false }: { event: MarketEvent; compact?: boolean }) {
  const impact = event.impact;
  // A range of nought to nought is an estimate that found nothing to add;
  // printing it beside the headline says "this costs you" in the colour of
  // a cost, and then says zero. Nothing is clearer.
  const priced = Boolean(
    impact?.estimated && impact.pctLow !== null && (impact.pctHigh ?? 0) !== 0
  );
  const saving = priced && isSaving(impact!.pctLow, impact!.pctHigh);
  const urgent = event.urgency === "high";

  const parts = [
    event.topic ? titleCase(event.topic) : null,
    event.source?.name ?? null,
    ago(event.publishedAt),
    event.why || null,
  ].filter((part): part is string => Boolean(part));

  return (
    <article className="flex items-start gap-3 border-b border-border py-3 last:border-b-0">
      <span
        aria-hidden="true"
        className={cn(
          "mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full",
          urgent ? "bg-negative" : "bg-border-control"
        )}
      />
      <div className="min-w-0 flex-1">
        <h3 className="text-body leading-snug font-medium">
          <Link href={`/feed/${event.id}`} className="hover:underline">
            {event.title}
          </Link>
        </h3>
        {event.implication && (
          <p className="mt-0.5 text-small text-text-muted">
            {event.implication.whyItMatters.split(/(?<=[.!?])\s/)[0]}{" "}
            <span className="text-min text-text-subtle">({event.implication.label})</span>
          </p>
        )}
        {!compact && event.summary && (
          <p className="mt-1 line-clamp-2 text-small leading-relaxed text-text-muted">
            {event.summary}
          </p>
        )}
        <p className="mt-1 text-min text-text-subtle">
          {urgent && <span className="font-medium text-negative-text">Urgent · </span>}
          {parts.join(" · ")}
        </p>
      </div>
      {priced && (
        <span
          className={cn(
            "tabular shrink-0 text-right text-small font-semibold whitespace-nowrap",
            saving ? "text-positive-text" : "text-negative-text"
          )}
        >
          {saving ? "saves " : ""}
          {range(impact!.pctLow, impact!.pctHigh, percent)}
          <span className="block text-min font-normal text-text-subtle">of monthly cost</span>
        </span>
      )}
    </article>
  );
}

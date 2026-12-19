"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown } from "lucide-react";
import Link from "next/link";
import { useId, useState } from "react";

import { WhyThisSource } from "@/components/freshness";
import { GlossaryText } from "@/components/glossary-text";
import { NotesShare } from "@/components/notes-share";
import { RelevanceControls } from "@/components/relevance-controls";
import { ListRow, MoneyRange, type RowTone } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { ago, isSaving, label } from "@/lib/format";
import type { MarketEvent } from "@/lib/types";

/**
 * One development, as every list in the product shows it.
 *
 * A ListRow: the dot says urgent, in the reader's favour, or neither; the
 * headline says what happened; one line says why it reached this reader;
 * the metadata says where it came from. The cost, where there is one, sits
 * at the end as a range and never a midpoint.
 *
 * An unpriced event says nothing rather than "not priced" on every row:
 * the absence of a figure is the message, and a page that repeats it
 * twenty times is shouting.
 */
export function EventCard({
  event,
  expandable = false,
}: {
  event: MarketEvent;
  compact?: boolean;
  /** Offer to open the summary and "why it matters" in place (the feed). */
  expandable?: boolean;
}) {
  const impact = event.impact;
  // A range of nought to nought is an estimate that found nothing to add;
  // printing it beside the headline says "this costs you" in the colour of
  // a cost, and then says zero. Nothing is clearer.
  const priced = Boolean(
    impact?.estimated &&
    impact.amountLow !== null &&
    (impact.amountHigh ?? 0) !== 0,
  );
  const saving = priced && isSaving(impact!.amountLow, impact!.amountHigh);
  const tone: RowTone =
    event.urgency === "high" ? "urgent" : saving ? "favourable" : "normal";

  const why = event.implication
    ? event.implication.whyItMatters.split(/(?<=[.!?])\s/)[0]
    : event.why
      ? sentence(event.why)
      : undefined;

  const row = (
    <ListRow
      href={`/feed/${event.id}`}
      rowId={event.id}
      tone={tone}
      title={event.title}
      why={why}
      meta={[
        // Matched since the reader's last visit. Words, not a colour, so
        // it reads the same to a screen reader and in either theme.
        event.isNew ? "New" : null,
        event.urgency === "high" ? "Urgent" : null,
        event.topic ? label(event.topic) : null,
        event.source?.name ?? null,
        ago(event.publishedAt),
      ]}
      aside={
        priced ? (
          <span className="block text-small font-semibold">
            {saving && <span className="text-positive-text">saves </span>}
            <MoneyRange
              low={impact!.amountLow}
              high={impact!.amountHigh}
              currency={impact!.currency}
              tone={saving ? "positive" : "negative"}
            />
            <span className="block text-min font-normal text-text-subtle">
              a month
            </span>
          </span>
        ) : undefined
      }
      className={expandable ? "min-w-0 flex-1" : undefined}
    />
  );
  if (!expandable) return row;
  return <Expandable event={event} row={row} />;
}

/**
 * A feed row that opens in place: the summary, why it matters and what to
 * watch, without leaving the list. Opening it fetches the item, which is
 * what marks it read on the server, exactly as opening its page does; the
 * full page stays for the evidence and the sources.
 */
function Expandable({
  event,
  row,
}: {
  event: MarketEvent;
  row: React.ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const queryClient = useQueryClient();
  const detail = useQuery({
    queryKey: ["event", event.id],
    queryFn: async () => {
      const found = await api.event(event.id);
      // Read now; the badge and the unread filter should know.
      void queryClient.invalidateQueries({
        queryKey: ["feed", "unread-count"],
      });
      return found;
    },
    enabled: open,
    staleTime: 60_000,
  });
  const shown = detail.data ?? event;

  return (
    <div data-feed-item={event.id}>
      <div className="flex items-start">
        {row}
        <button
          type="button"
          data-expand-toggle
          aria-expanded={open}
          aria-controls={panelId}
          aria-label={
            open ? `Close ${event.title}` : `Open ${event.title} here`
          }
          onClick={() => setOpen(!open)}
          className="mt-2 grid h-10 w-10 shrink-0 place-items-center rounded-control text-text-subtle transition-colors duration-150 hover:bg-sunken hover:text-text"
        >
          <ChevronDown
            className={cn(
              "h-4 w-4 transition-transform duration-150 motion-reduce:transition-none",
              open && "rotate-180",
            )}
            strokeWidth={1.75}
            aria-hidden="true"
          />
        </button>
      </div>
      {open && (
        <div
          id={panelId}
          className="mb-3 ms-[1.125rem] me-10 space-y-2 border-s-2 border-border ps-3 text-body"
        >
          {shown.summary ? (
            <p className="text-text">
              <GlossaryText text={shown.summary} />
            </p>
          ) : (
            <p className="text-text-subtle">
              No summary was written for this item.
            </p>
          )}
          {shown.implication && (
            <div>
              <p className="text-overline uppercase text-text-subtle">
                Why it matters
              </p>
              <p className="text-text-muted">
                <GlossaryText text={shown.implication.whyItMatters} />
              </p>
              {shown.implication.whatToWatch && (
                <p className="mt-1 text-small text-text-muted">
                  <span className="font-medium text-text">What to watch: </span>
                  {shown.implication.whatToWatch}
                </p>
              )}
              <p className="mt-1 text-min text-text-subtle">
                {shown.implication.label}
              </p>
            </div>
          )}
          <WhyThisSource source={shown.source} />
          <RelevanceControls event={shown} />
          <NotesShare
            target={{ kind: "item", id: event.id }}
            note={shown.note}
            tags={shown.tags}
          />
          <Link
            href={`/feed/${event.id}`}
            className="inline-block text-small font-medium underline underline-offset-2"
          >
            Open the full page
          </Link>
        </div>
      )}
    </div>
  );
}

/** "you buy diesel" becomes "Because you buy diesel." */
function sentence(why: string): string {
  const trimmed = why.trim().replace(/\.$/, "");
  return `Because ${trimmed}.`;
}

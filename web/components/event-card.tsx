"use client";

import { ListRow, MoneyRange, type RowTone } from "@/components/ui/primitives";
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
export function EventCard({ event }: { event: MarketEvent; compact?: boolean }) {
  const impact = event.impact;
  // A range of nought to nought is an estimate that found nothing to add;
  // printing it beside the headline says "this costs you" in the colour of
  // a cost, and then says zero. Nothing is clearer.
  const priced = Boolean(
    impact?.estimated && impact.amountLow !== null && (impact.amountHigh ?? 0) !== 0
  );
  const saving = priced && isSaving(impact!.amountLow, impact!.amountHigh);
  const tone: RowTone = event.urgency === "high" ? "urgent" : saving ? "favourable" : "normal";

  const why = event.implication
    ? event.implication.whyItMatters.split(/(?<=[.!?])\s/)[0]
    : event.why
      ? sentence(event.why)
      : undefined;

  return (
    <ListRow
      href={`/feed/${event.id}`}
      rowId={event.id}
      tone={tone}
      title={event.title}
      why={why}
      meta={[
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
            <span className="block text-min font-normal text-text-subtle">a month</span>
          </span>
        ) : undefined
      }
    />
  );
}

/** "you buy diesel" becomes "Because you buy diesel." */
function sentence(why: string): string {
  const trimmed = why.trim().replace(/\.$/, "");
  return `Because ${trimmed}.`;
}

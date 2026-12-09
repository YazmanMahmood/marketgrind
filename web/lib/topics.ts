import { titleCase } from "@/lib/format";
import type { MarketEvent } from "@/lib/types";

export interface TopicRow {
  topic: string;
  label: string;
  /** Developments on this topic in the period. Counted, not estimated. */
  count: number;
  /** How many of those carried an urgency of "high". */
  urgent: number;
}

/**
 * Count a set of items by topic.
 *
 * The overview's three lists can carry the same article — a risk is also
 * recent — so items are counted once by id. Items with no topic are left
 * out rather than bucketed as "other": a bar labelled "other" is a bar
 * nobody can click through to.
 */
export function byTopic(events: MarketEvent[]): TopicRow[] {
  const seen = new Set<number>();
  const rows = new Map<string, TopicRow>();
  for (const event of events) {
    if (seen.has(event.id) || !event.topic) continue;
    seen.add(event.id);
    const row = rows.get(event.topic) ?? {
      topic: event.topic,
      label: titleCase(event.topic),
      count: 0,
      urgent: 0,
    };
    row.count += 1;
    if (event.urgency === "high") row.urgent += 1;
    rows.set(event.topic, row);
  }
  return Array.from(rows.values());
}

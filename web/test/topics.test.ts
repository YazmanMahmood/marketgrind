import { describe, expect, it } from "vitest";

import { byTopic } from "@/lib/topics";
import type { MarketEvent } from "@/lib/types";

/**
 * The topic chart's rows.
 *
 * Counts are the one figure on the overview nobody can dispute, which is
 * only true if they are counted honestly: once per article, and only where
 * there is a topic to file it under.
 */

function event(overrides: Partial<MarketEvent>): MarketEvent {
  return {
    id: 1,
    title: "A headline",
    summary: null,
    url: "https://example.invalid/",
    publishedAt: null,
    topic: "fuel",
    category: null,
    urgency: null,
    source: null,
    why: "",
    matchReason: null,
    matchedValue: null,
    read: false,
    saved: false,
    facts: [],
    impact: null,
    implication: null,
    ...overrides,
  };
}

describe("byTopic", () => {
  it("counts an article once however many lists it is in", () => {
    // The overview's risks are also recent. The same row twice is not two
    // developments.
    const same = event({ id: 7, topic: "fuel", urgency: "high" });
    const rows = byTopic([same, same, event({ id: 8, topic: "fuel" })]);

    expect(rows).toEqual([{ topic: "fuel", label: "Fuel", count: 2, urgent: 1 }]);
  });

  it("leaves out what has no topic rather than inventing 'other'", () => {
    const rows = byTopic([event({ id: 1, topic: null }), event({ id: 2, topic: "tax_fbr" })]);

    expect(rows.map((row) => row.topic)).toEqual(["tax_fbr"]);
  });

  it("keeps the urgent count inside the total, never beside it", () => {
    const rows = byTopic([
      event({ id: 1, topic: "fuel", urgency: "high" }),
      event({ id: 2, topic: "fuel", urgency: "high" }),
      event({ id: 3, topic: "fuel", urgency: "low" }),
    ]);

    expect(rows[0].count).toBe(3);
    expect(rows[0].urgent).toBe(2);
    expect(rows[0].urgent).toBeLessThanOrEqual(rows[0].count);
  });
});

import { describe, expect, it } from "vitest";

import { isSaving, money, moneyIn, percent, points, range } from "@/lib/format";

/**
 * How figures are written.
 *
 * These are the browser half of two rules the Python side already enforces,
 * and the half that had no tests. A money figure never travels without its
 * currency, and a range is never collapsed to a midpoint — both are decided
 * in the backend and both can be thrown away here, at the last possible
 * moment, by a formatter that drops a symbol or averages two numbers.
 */

describe("money", () => {
  it("writes a figure the way its own market writes it", () => {
    // Pakistan groups in lakh and crore. Writing 1,20,00,000 as "12.0m" is
    // not a rounding choice, it is a different numbering system.
    expect(money(12_000_000, "PKR")).toBe("Rs 1.2 crore");
    expect(money(250_000, "PKR")).toBe("Rs 2.5 lakh");
    // Lakh and crore are not a property of the rupee, they are the South
    // Asian numbering system. A reader in Riyadh gets neither.
    expect(money(12_000_000, "SAR")).toBe("SR 12m");
  });

  it("never writes a currency it was not given", () => {
    // The bug this guards is the one the backend was audited for: a hard
    // coded "Rs" that is right until somebody opens an account elsewhere.
    expect(money(5000, "SAR")).not.toContain("Rs");
    expect(money(5000, "AED")).not.toContain("Rs");
    expect(money(5000, "PKR")).not.toContain("SR");
  });

  it("degrades an unknown currency to rupees rather than blanking the page", () => {
    // Deliberate, and worth pinning: this is on every path that renders
    // money, and a profile carrying a currency we do not have -- a
    // hand-edited row, a market withdrawn -- should still render. USD is
    // not a launched market, so it takes this path.
    expect(money(5000, "USD")).toBe(money(5000, "PKR"));
  });

  it("rounds a thousands figure to the nearest hundred", () => {
    // The hundreds digit of an estimate is already further than the
    // arithmetic can honestly see; printing units would imply precision.
    expect(money(9649, "PKR")).toBe("Rs 9,600");
  });

  it("says nothing rather than zero when there is no figure", () => {
    // Null means "we have not worked this out". Printing "Rs 0" would be a
    // claim, and a wrong one.
    expect(money(null, "PKR")).toBe("—");
    expect(money(undefined, "PKR")).toBe("—");
    expect(money(Number.NaN, "PKR")).toBe("—");
  });

  it("binds a currency once for a range", () => {
    expect(moneyIn("PKR")(250_000)).toBe("Rs 2.5 lakh");
  });
});

describe("range", () => {
  it("shows both ends and never a midpoint", () => {
    const written = range(6200, 9600, moneyIn("PKR"));

    expect(written).toContain("6,200");
    expect(written).toContain("9,600");
    // 7,900 is the midpoint. The width is the honest uncertainty, and the
    // backend refuses to publish a midpoint precisely so that nothing
    // downstream can imply one.
    expect(written).not.toContain("7,900");
  });

  it("puts the smaller end first however it was handed them", () => {
    expect(range(9600, 6200, moneyIn("PKR"))).toBe(range(6200, 9600, moneyIn("PKR")));
  });

  it("refuses a half-known band rather than guessing the other end", () => {
    expect(range(6200, null, moneyIn("PKR"))).toBe("—");
    expect(range(null, 9600, moneyIn("PKR"))).toBe("—");
  });
});

describe("percent and points", () => {
  it("keeps precision where a small number still means something", () => {
    expect(percent(0.0123)).toBe("1.2%");
    expect(percent(0.4)).toBe("40%");
  });

  it("admits when a figure is too small to write", () => {
    expect(percent(0.00001)).toBe("under 0.01%");
  });

  it("says nothing rather than zero when there is no figure", () => {
    expect(percent(null)).toBe("—");
  });

  it("does not format percentage points as percentages", () => {
    // A policy rate going from 20% to 21% rose one percentage point, not one
    // per cent. Formatting one with the other's function is the only way the
    // two get confused, so they have separate functions — and separate
    // tests, so that a later "tidy-up" cannot quietly merge them.
    expect(points(1)).not.toBe(percent(1));
  });
});

describe("isSaving", () => {
  it("reads a band below zero as money kept, not money spent", () => {
    expect(isSaving(-9600, -6200)).toBe(true);
    expect(isSaving(6200, 9600)).toBe(false);
  });

  it("is not a saving when we do not know", () => {
    expect(isSaving(null, 9600)).toBe(false);
  });
});

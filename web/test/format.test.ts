import { afterEach, beforeEach, describe, expect, it } from "vitest";

import {
  exactMoney,
  figure,
  fullDate,
  isSaving,
  label,
  money,
  moneyIn,
  percent,
  points,
  range,
  shortDate,
} from "@/lib/format";
import { setViewerCountry } from "@/lib/markets";

import fixture from "../../tests/fixtures/money.json";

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
    // hand-edited row, a market withdrawn -- should still render.
    expect(money(5000, "XXX")).toBe(money(5000, "PKR"));
  });

  it("writes every market the way tests/fixtures/money.json says, as Babel does", () => {
    // The fixture is the contract between this formatter and the Python
    // one; the strings are written by hand so neither side is the other's
    // oracle. A locale decides the separators and the symbol's side; the
    // symbol is the product's own.
    for (const c of fixture.cases) {
      if ("estimate" in c) expect(money(c.amount, c.currency, c.country), JSON.stringify(c)).toBe(c.estimate);
      if ("exact" in c) expect(exactMoney(c.amount, c.currency, c.country), JSON.stringify(c)).toBe(c.exact);
    }
  });

  it("writes a shared currency in the viewer's conventions when no country is named", () => {
    setViewerCountry("DE");
    try {
      expect(money(6200, "EUR")).toBe("6.200 €");
      // A figure in another currency is still that currency's.
      expect(money(6200, "PKR")).toBe("Rs 6,200");
    } finally {
      setViewerCountry(null);
    }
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

describe("dates", () => {
  it("puts the month first for a business in the United States, and only there", () => {
    setViewerCountry("US");
    try {
      expect(fullDate("2026-12-17")).toBe("Dec 17, 2026");
      expect(shortDate("2026-12-17")).toBe("Dec 17");
    } finally {
      setViewerCountry(null);
    }
    expect(fullDate("2026-12-17")).toBe("17 Dec 2026");
  });

  // Node reads TZ when a Date is formatted, so a test can put the viewer
  // in California. Somewhere west of Greenwich is the point: UTC midnight
  // is the evening before there.
  const zone = process.env.TZ;
  beforeEach(() => {
    process.env.TZ = "America/Los_Angeles";
  });
  afterEach(() => {
    if (zone === undefined) delete process.env.TZ;
    else process.env.TZ = zone;
  });

  it("keeps a date-only string on its own day wherever it is read", () => {
    // "2026-12-09" is a calendar date, not an instant. Parsed as UTC
    // midnight and written in Los Angeles it became 8 December, and every
    // effective date and development day was shown a day early to anybody
    // west of Greenwich.
    expect(fullDate("2026-12-09")).toBe("9 Dec 2026");
    expect(shortDate("2026-12-09")).toBe("9 Dec");
  });

  it("still places a datetime in the viewer's own zone", () => {
    // An article published at three in the morning UTC did come out the
    // evening before in Los Angeles. A datetime carries its offset and is
    // left alone; only the bare date is pinned.
    expect(fullDate("2026-12-09T03:00:00Z")).toBe("8 Dec 2026");
    expect(shortDate("2026-12-09T03:00:00Z")).toBe("8 Dec");
  });

  it("says nothing rather than a date when there is none", () => {
    expect(fullDate(null)).toBe("—");
    expect(shortDate("not a date")).toBe("—");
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

describe("label", () => {
  it("writes a rate pair as a pair and a regulator as initials", () => {
    expect(label("usd_pkr")).toBe("USD/PKR");
    expect(label("interest_rate_sbp")).toBe("Interest rate SBP");
    expect(label("stock_market_psx")).toBe("Stock market PSX");
    expect(label("regulation_secp")).toBe("Regulation SECP");
    expect(label("kse_100_index")).toBe("KSE 100 index");
  });

  it("is sentence case for everything else and says nothing for nothing", () => {
    expect(label("commodity_prices")).toBe("Commodity prices");
    expect(label("price-change")).toBe("Price change");
    expect(label("Sent")).toBe("Sent");
    expect(label(null)).toBe("");
  });
});

describe("figure", () => {
  it("drops the zeros a database stored and keeps the digits that mean something", () => {
    expect(figure(308.75)).toBe("308.75");
    expect(figure(308.7500)).toBe("308.75");
    expect(figure(1800)).toBe("1,800");
    expect(figure(12.345)).toBe("12.35");
    expect(figure(0.5, "PKR per unit")).toBe("0.5 PKR per unit");
    expect(figure(null)).toBe("");
  });
});

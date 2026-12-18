import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { WeeklyBriefSheet } from "@/components/weekly-brief";
import type { WeeklyBrief } from "@/lib/types";

/** The weekly brief as one page, and as the shared copy that links nowhere private. */

const BRIEF: WeeklyBrief = {
  business: "Ravi Logistics",
  weekEnding: "2026-12-21",
  currency: "PKR",
  items: [{ articleId: 7, title: "Diesel up", why: "Because you buy diesel.", urgent: true, source: "Dawn", publishedAt: null }],
  exposureLow: 6200,
  exposureHigh: 9600,
  priced: 2,
  canPrice: true,
  totalItems: 12,
  urgentCount: 3,
  upcoming: [],
  sharedUntil: null,
};

describe("the weekly brief", () => {
  it("states the week, the cost range and the developments with links", () => {
    render(<WeeklyBriefSheet brief={BRIEF} />);
    expect(screen.getByRole("heading", { name: "Ravi Logistics" })).toBeInTheDocument();
    expect(screen.getByText(/12 developments, 3 urgent/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Diesel up" })).toHaveAttribute("href", "/feed/7");
    expect(screen.getByText(/not financial advice/)).toBeInTheDocument();
  });

  it("does not link into the owner's feed on a shared copy", () => {
    render(<WeeklyBriefSheet brief={BRIEF} linkItems={false} />);
    expect(screen.queryByRole("link", { name: "Diesel up" })).not.toBeInTheDocument();
    expect(screen.getByText("Diesel up")).toBeInTheDocument();
  });

  it("says why there is no figure rather than showing nought", () => {
    render(<WeeklyBriefSheet brief={{ ...BRIEF, exposureHigh: 0, exposureLow: 0, canPrice: false }} />);
    expect(screen.getByText(/no cost split yet/)).toBeInTheDocument();
  });
});

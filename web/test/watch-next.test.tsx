import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { WatchNextList } from "@/components/watch-next";

/**
 * What to watch next. Each event shows its date, what kind it is and the
 * official page it came from; a market with no calendar is named, so an
 * empty fortnight is not mistaken for a quiet one.
 */
describe("what to watch next", () => {
  it("links each event to its official source", () => {
    render(
      <WatchNextList
        data={{
          days: 14,
          items: [
            {
              country: "PK",
              kind: "central_bank",
              kindLabel: "Central bank decision",
              title: "Monetary Policy Committee meeting",
              date: "2027-01-26",
              sourceName: "State Bank of Pakistan",
              sourceUrl: "https://www.sbp.org.pk/",
              verifiedOn: "2026-12-18",
              note: null,
            },
          ],
          marketsWithoutCalendar: [],
        }}
      />
    );
    expect(screen.getByText("Monetary Policy Committee meeting")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /State Bank of Pakistan/ })).toHaveAttribute(
      "href",
      "https://www.sbp.org.pk/"
    );
  });

  it("names the markets it holds no calendar for instead of looking quiet", () => {
    render(<WatchNextList data={{ days: 14, items: [], marketsWithoutCalendar: ["AE"] }} />);
    expect(screen.getByText(/Nothing scheduled in the next 14 days/)).toBeInTheDocument();
    expect(screen.getByText(/Not available in AE yet/)).toBeInTheDocument();
  });
});

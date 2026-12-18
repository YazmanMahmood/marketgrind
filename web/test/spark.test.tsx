import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { SparkChart, TrendArrow } from "@/components/charts";

/**
 * The sparkline on each "what moved" tile.
 *
 * Same rules as the full chart: drawn only from two or more dated
 * printed readings, nothing interpolated, and the direction says itself.
 */
describe("SparkChart", () => {
  it("draws nothing from a single reading", () => {
    const { container } = render(
      <SparkChart points={[{ date: "2026-12-01", value: 100 }]} rising={false} />
    );
    expect(container.querySelector("svg")).toBeNull();
  });

  it("draws one line through every dated reading and says which way it went", () => {
    render(
      <SparkChart
        points={[
          { date: "2026-12-01", value: 100 },
          { date: "", value: 999 },
          { date: "2026-12-05", value: 110 },
          { date: "2026-12-09", value: 120 },
        ]}
        rising
      />
    );
    const svg = screen.getByRole("img", { name: "3 readings from 1 Dec to 9 Dec, up, latest 120" });
    const path = svg.querySelector("path")!;
    // Hover targets are circles; the line is the one path.
    expect(svg.querySelectorAll("path")).toHaveLength(1);
    expect(path.getAttribute("d")!.split(" ")).toHaveLength(3);
    expect(path.getAttribute("fill")).toBe("none");
  });

  it("names a fall as such", () => {
    render(
      <SparkChart
        points={[
          { date: "2026-12-01", value: 120 },
          { date: "2026-12-09", value: 100 },
        ]}
        rising={false}
      />
    );
    expect(screen.getByRole("img", { name: /, down, latest 100$/ })).toBeInTheDocument();
  });
});

describe("hover and trend", () => {
  it("names each reading's value, date and source for a hover", () => {
    const { container } = render(
      <SparkChart
        rising
        unit="PKR per litre"
        label="Diesel"
        points={[
          { date: "2026-12-01", value: 270, source: "Dawn" },
          { date: "2026-12-16", value: 275.5, source: "OGRA" },
        ]}
      />
    );
    const titles = Array.from(container.querySelectorAll("title")).map((node) => node.textContent);
    expect(titles).toHaveLength(2);
    expect(titles[1]).toContain("275.5 PKR per litre");
    expect(titles[1]).toContain("OGRA");
    expect(screen.getByRole("img").getAttribute("aria-label")).toMatch(/^Diesel: 2 readings .* up, latest 275.5 PKR per litre$/);
  });

  it("says which way a count moved, in words, and stays neutral", () => {
    render(<TrendArrow current={7} previous={4} />);
    const words = screen.getByText("3 more than last week");
    expect(words.parentElement?.className).toContain("text-text-subtle");
  });

  it("colours a price rise as a cost only when told it is one", () => {
    render(<TrendArrow current={10} previous={12} tone="cost" />);
    expect(screen.getByText("2 fewer than last week").parentElement?.className).toContain("text-positive-text");
  });

  it("says nothing without an earlier figure", () => {
    const { container } = render(<TrendArrow current={3} previous={undefined} />);
    expect(container).toBeEmptyDOMElement();
  });
});

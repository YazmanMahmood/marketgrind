import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { SparkChart } from "@/components/charts";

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
    const svg = screen.getByRole("img", { name: "3 printed readings, rising" });
    const path = svg.querySelector("path")!;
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
    expect(screen.getByRole("img", { name: /falling or flat/ })).toBeInTheDocument();
  });
});

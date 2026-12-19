"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { Card, CardBody, CardHeader } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { fullDate, moneyIn } from "@/lib/format";

/**
 * One essential item's price across cities, exactly as the statistics
 * bureau published it: the average as a bar, the range collected beside
 * it, cheapest first, the reader's own city marked. Nothing is computed
 * here beyond drawing the bars to one scale.
 */
export function CityPricesCard() {
  const [item, setItem] = useState<string | undefined>(undefined);
  const data = useQuery({ queryKey: ["city-prices", item ?? ""], queryFn: () => api.cityPrices(item) });
  const prices = data.data;
  if (!prices || !Array.isArray(prices.rows)) return null;
  if (prices.note) {
    return (
      <Card>
        <CardHeader title="Across cities" />
        <CardBody>
          <p className="text-small text-text-muted">{prices.note}</p>
        </CardBody>
      </Card>
    );
  }
  if (prices.rows.length === 0) return null;
  const format = moneyIn(prices.currency);
  const top = Math.max(...prices.rows.map((row) => row.high));

  return (
    <Card>
      <CardHeader
        title="Across cities"
        help="The minimum, average and maximum price the Pakistan Bureau of Statistics collected in each city for its weekly Sensitive Price Indicator. Cities it did not collect that week are left out."
      />
      <CardBody className="space-y-3">
        <div className="flex flex-wrap items-end justify-between gap-2">
          <label className="text-small text-text-muted">
            Item
            <select
              value={prices.item ?? ""}
              onChange={(event) => setItem(event.target.value)}
              className="mt-1 block max-w-full rounded-control border border-border-control bg-surface px-2.5 py-1.5 text-small text-text"
            >
              {prices.items.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </select>
          </label>
          <p className="text-small text-text-subtle">
            {prices.unit ? `Per ${prices.unit.toLowerCase()} · ` : ""}collected {fullDate(prices.collectedOn)}
          </p>
        </div>
        <ol className="space-y-1.5" aria-label={`${prices.item} by city, cheapest first`}>
          {prices.rows.map((row) => {
            const mine = row.city === prices.yourCity;
            return (
              <li key={row.city} className="grid grid-cols-[7rem_1fr_auto] items-center gap-3 text-small">
                <span className={cn("truncate", mine ? "font-semibold text-text" : "text-text-muted")}>
                  {row.city}
                  {mine && <span className="sr-only"> (your city)</span>}
                </span>
                <span className="relative h-2 rounded-full bg-sunken" aria-hidden="true">
                  <span
                    className={cn("absolute inset-y-0 start-0 rounded-full", mine ? "bg-primary" : "bg-text-subtle")}
                    style={{ width: `${(row.average / top) * 100}%` }}
                  />
                </span>
                <span className="tabular text-end text-text">
                  {format(row.average)}
                  <span className="block text-min text-text-subtle">
                    {format(row.low)} to {format(row.high)}
                  </span>
                </span>
              </li>
            );
          })}
        </ol>
        <p className="text-min text-text-subtle">
          Source: {prices.sourceName}
          {prices.releaseUrl && (
            <>
              {" · "}
              <a href={prices.releaseUrl} target="_blank" rel="noopener noreferrer" className="underline underline-offset-2">
                release
              </a>
            </>
          )}
          {prices.fileUrl && (
            <>
              {" · "}
              <a href={prices.fileUrl} target="_blank" rel="noopener noreferrer" className="underline underline-offset-2">
                spreadsheet
              </a>
            </>
          )}
        </p>
      </CardBody>
    </Card>
  );
}

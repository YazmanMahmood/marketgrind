"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { IndicatorChart } from "@/components/charts";
import { Card, CardBody, CardHeader, Skeleton } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { figure, percent } from "@/lib/format";

/**
 * "What you depend on", on the overview.
 *
 * The earlier version of this panel rendered only the dependencies we held a
 * price for. A Lahore construction company therefore read "you depend on
 * cement and diesel", when what we meant was "we have prices for two of the
 * thirty-one things you depend on". Those are different statements and only
 * one of them is true.
 *
 * So the priced ones lead — they are what a reader came for — and the rest
 * are listed by name underneath, with a count, so the shape of what we know
 * is visible without the panel growing to thirty-one charts. The full
 * editable list is one click away.
 */
export function DependencyPanel() {
  const { data, isLoading } = useQuery({
    queryKey: ["dependencies", "3m"],
    queryFn: () => api.dependencies("3m"),
  });

  if (isLoading) {
    return (
      <Card>
        <CardHeader title="What you depend on" />
        <CardBody>
          <Skeleton className="h-40" />
        </CardBody>
      </Card>
    );
  }

  if (!data) return null;

  const active = data.items.filter((item) => item.enabled);
  const priced = active.filter((item) => item.observations > 0);
  const waiting = active.filter((item) => item.observations === 0);

  return (
    <Card>
      <CardHeader
        title="What you depend on"
        help="Prices printed in an article and checked against its text. Nothing here is estimated."
        action={
          <Link
            href="/costs/buying"
            className="shrink-0 text-small text-positive-text underline-offset-2 hover:underline"
          >
            Manage list
          </Link>
        }
      />
      <CardBody>
        {active.length === 0 ? (
          <p className="py-6 text-center text-small text-text-subtle">
            Nothing on your list yet.{" "}
            <Link href="/costs/buying" className="text-positive-text hover:underline">
              Add what your business buys
            </Link>
            .
          </p>
        ) : (
          <>
            {priced.length > 0 && (
              <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
                {priced.slice(0, 8).map((item) => (
                  <Link
                    key={item.slug}
                    href="/costs/buying"
                    className="rounded-control border border-border p-3 transition-colors hover:border-positive"
                  >
                    <div className="flex items-baseline justify-between gap-2">
                      <span className="text-body font-medium">{item.label}</span>
                      {item.change !== null && (
                        <span
                          className={cn(
                            "tabular text-small",
                            item.direction === "up"
                              ? "text-negative-text"
                              : item.direction === "down"
                                ? "text-positive-text"
                                : "text-text-subtle"
                          )}
                        >
                          {percent(item.change, true)}
                        </span>
                      )}
                    </div>
                    <p className="tabular mt-0.5 text-h3 font-semibold">
                      {item.latestValue !== null ? figure(item.latestValue) : <span className="text-text-subtle">No price yet</span>}
                      <span className="ms-1 text-min font-normal text-text-subtle">
                        {item.unit}
                      </span>
                    </p>
                    <p className="mt-1 text-min text-text-subtle">
                      {item.observations} {item.observations === 1 ? "reading" : "readings"}
                    </p>
                  </Link>
                ))}
              </div>
            )}

            {waiting.length > 0 && (
              <div className={cn(priced.length > 0 && "mt-4 border-t border-border pt-3")}>
                <p className="text-small text-text-subtle">
                  <span className="font-medium text-text">
                    {waiting.length} more tracked, no price collected yet
                  </span>{" "}
                  — they appear above as soon as an article prints a figure for one. We do
                  not estimate prices.
                </p>
                <p className="mt-1.5 text-min text-text-subtle">
                  {waiting
                    .slice(0, 14)
                    .map((item) => item.label)
                    .join(" · ")}
                  {waiting.length > 14 && ` · and ${waiting.length - 14} more`}
                </p>
              </div>
            )}
          </>
        )}
      </CardBody>
    </Card>
  );
}

/** Re-exported so the overview keeps one import for its charts. */
export { IndicatorChart };

"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import {
  Card,
  CardBody,
  EmptyState,
  PageHeader,
  Segmented,
  SkeletonRows,
} from "@/components/ui/primitives";
import { GlossaryText } from "@/components/glossary-text";
import { api } from "@/lib/api";
import { fullDate } from "@/lib/format";
import { daysUntil } from "@/lib/regulations";
import type { Regulation } from "@/lib/types";

const VIEWS = [
  { value: "upcoming", label: "Taking effect" },
  { value: "all", label: "All recent" },
];

const REGIONS = new Intl.DisplayNames(["en"], { type: "region" });
function countryName(code: string): string {
  try {
    return REGIONS.of(code) ?? code;
  } catch {
    return code;
  }
}

function when(row: Regulation): string | null {
  if (!row.effectiveOn) return null;
  const days = daysUntil(row.effectiveOn);
  const date = fullDate(row.effectiveOn);
  if (days > 1) return `Takes effect ${date}, in ${days} days`;
  if (days === 1) return `Takes effect tomorrow, ${date}`;
  if (days === 0) return `Takes effect today, ${date}`;
  return `In force since ${date}`;
}

/**
 * Official regulations in the reader's markets: the publisher's number,
 * title and summary, the date it was made and the date it takes effect, as
 * the publisher states them. Each market without a verified source says why.
 */
export default function RegulationsPage() {
  const [view, setView] = useState("upcoming");
  const data = useQuery({
    queryKey: ["regulations", view],
    queryFn: () => api.regulations(view === "upcoming"),
  });

  return (
    <div className="space-y-5">
      <PageHeader
        title="Regulations"
        lede="New rules from official registers, with the date each was made and the date it takes effect, as the publisher states them."
        action={
          <Segmented
            label="Show"
            options={VIEWS}
            value={view}
            onChange={setView}
          />
        }
      />
      {data.data?.coverage.some((row) => row.note) && (
        <ul className="space-y-1 text-small text-text-muted">
          {data.data.coverage
            .filter((row) => row.note)
            .map((row) => (
              <li key={row.country}>
                <span className="font-medium text-text">
                  {countryName(row.country)}:
                </span>{" "}
                {row.note}
              </li>
            ))}
        </ul>
      )}
      <Card>
        <CardBody>
          {data.isLoading || !data.data ? (
            <SkeletonRows rows={6} />
          ) : data.data.items.length === 0 ? (
            <EmptyState
              title={
                view === "upcoming"
                  ? "Nothing taking effect in your markets."
                  : "No regulations held for your markets yet."
              }
              description="Regulations appear here once they are read from an official register for a market you follow."
            />
          ) : (
            <ol className="divide-y divide-border">
              {data.data.items.map((row) => (
                <li key={row.id} className="space-y-1 py-3">
                  <p className="text-min uppercase tracking-wide text-text-subtle">
                    {row.number} · {countryName(row.country)}
                  </p>
                  <a
                    href={row.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="block font-medium text-text hover:underline"
                  >
                    {row.title}
                  </a>
                  {row.summary && (
                    <p className="text-small text-text-muted">
                      <GlossaryText text={row.summary} />
                    </p>
                  )}
                  <p className="text-small text-text">
                    {when(row) ?? "No date of effect stated"}
                    {row.issuedOn && (
                      <span className="text-text-subtle">
                        {" "}
                        · made {fullDate(row.issuedOn)}
                      </span>
                    )}
                  </p>
                  {row.sectors.length > 0 && (
                    <p className="text-min text-text-subtle">
                      Sectors: {row.sectors.join(", ")}
                    </p>
                  )}
                  <p className="text-min text-text-subtle">
                    Source: {row.source}
                  </p>
                </li>
              ))}
            </ol>
          )}
        </CardBody>
      </Card>
    </div>
  );
}

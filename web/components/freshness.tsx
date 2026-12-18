"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { api } from "@/lib/api";
import { ago, fullDate } from "@/lib/format";
import type { Freshness as FreshnessData, Source } from "@/lib/types";

/**
 * "Updated 2 hours ago", for the data a page shows. The full time is in
 * the title for anyone who wants it. Nothing when nothing is known: a page
 * that says "Updated never" is noise.
 */
export function Freshness({ kind }: { kind: keyof FreshnessData }) {
  const data = useQuery({ queryKey: ["freshness"], queryFn: api.freshness, staleTime: 60_000 });
  const at = data.data?.[kind];
  if (!at) return null;
  const words = kind === "sourcesCheckedAt" ? "Sources checked" : "Updated";
  return (
    <span className="text-small text-text-subtle" title={new Date(at).toLocaleString()}>
      {words} {ago(at)}
    </span>
  );
}

const REGIONS = typeof Intl !== "undefined" && "DisplayNames" in Intl ? new Intl.DisplayNames(["en"], { type: "region" }) : null;

/**
 * "Why this source": the kind of publisher it is, its country, how much
 * weight we give it, and when we last read it. A disclosure rather than a
 * hover, so it works by touch and keyboard alike.
 */
export function WhyThisSource({ source }: { source: Source | null | undefined }) {
  const [open, setOpen] = useState(false);
  if (!source) return null;
  let country: string | null = null;
  try {
    country = source.country ? (REGIONS?.of(source.country) ?? source.country) : null;
  } catch {
    country = source.country ?? null;
  }
  return (
    <div className="text-small">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="text-text-muted underline decoration-dotted underline-offset-2 hover:text-text"
      >
        Why this source
      </button>
      {open && (
        <dl className="mt-1.5 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 rounded-control border border-border bg-sunken px-3 py-2">
          <dt className="text-text-subtle">Source</dt>
          <dd className="text-text">{source.name}</dd>
          {source.tierLabel && (
            <>
              <dt className="text-text-subtle">Kind</dt>
              <dd className="text-text">
                {source.tierLabel}
                {source.tier ? ` (tier ${source.tier})` : ""}
              </dd>
            </>
          )}
          {country && (
            <>
              <dt className="text-text-subtle">Country</dt>
              <dd className="text-text">{country}</dd>
            </>
          )}
          {source.credibility != null && (
            <>
              <dt className="text-text-subtle">Weight we give it</dt>
              <dd className="tabular text-text">{source.credibility} of 100</dd>
            </>
          )}
          <dt className="text-text-subtle">Last read</dt>
          <dd className="text-text">
            {source.lastSuccessAt ? `${ago(source.lastSuccessAt)} (${fullDate(source.lastSuccessAt)})` : "Not recorded"}
          </dd>
        </dl>
      )}
    </div>
  );
}

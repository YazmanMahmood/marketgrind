"use client";

import Link from "next/link";

import { MoneyRange } from "@/components/ui/primitives";
import { fullDate, shortDate } from "@/lib/format";
import type { WeeklyBrief } from "@/lib/types";

/**
 * The weekly brief as one printable page. Shared by the in-app tab and the
 * public shared copy; `linkItems` is off on the shared copy, whose reader
 * cannot open the owner's feed.
 */
export function WeeklyBriefSheet({ brief, linkItems = true }: { brief: WeeklyBrief; linkItems?: boolean }) {
  return (
    <article className="space-y-6 rounded-card border border-border bg-surface p-5 print:border-0 print:p-0">
      <header>
        <p className="text-overline uppercase text-text-subtle">Weekly brief</p>
        <h1 className="mt-1 font-serif text-h2 font-semibold">{brief.business}</h1>
        <p className="mt-1 text-small text-text-muted">
          The week to {fullDate(brief.weekEnding)} · {brief.totalItems} developments, {brief.urgentCount} urgent
        </p>
      </header>

      <section>
        <h2 className="text-h3 font-semibold">What it may cost you</h2>
        {brief.exposureHigh > 0 ? (
          <p className="mt-1 text-body">
            <MoneyRange low={brief.exposureLow} high={brief.exposureHigh} currency={brief.currency} /> a month,
            from {brief.priced} distinct {brief.priced === 1 ? "change" : "changes"} this week. An estimate based on
            the business profile and public figures, not financial advice.
          </p>
        ) : (
          <p className="mt-1 text-body text-text-muted">
            {brief.canPrice
              ? "Nothing this week could be priced against the business."
              : "Not priced: the business profile has no cost split yet."}
          </p>
        )}
      </section>

      <section>
        <h2 className="text-h3 font-semibold">The week&apos;s developments</h2>
        {brief.items.length === 0 ? (
          <p className="mt-1 text-body text-text-muted">Nothing reached the business this week.</p>
        ) : (
          <ol className="mt-2 list-decimal space-y-2 ps-5">
            {brief.items.map((item) => (
              <li key={item.articleId}>
                {linkItems ? (
                  <Link href={`/feed/${item.articleId}`} className="font-medium underline-offset-2 hover:underline">
                    {item.title}
                  </Link>
                ) : (
                  <span className="font-medium">{item.title}</span>
                )}
                <span className="block text-small text-text-muted">
                  {[item.urgent ? "Urgent" : null, item.source, item.why].filter(Boolean).join(" · ")}
                </span>
              </li>
            ))}
          </ol>
        )}
      </section>

      <section>
        <h2 className="text-h3 font-semibold">Next week</h2>
        {brief.upcoming.length === 0 ? (
          <p className="mt-1 text-body text-text-muted">Nothing scheduled on the official calendars we hold.</p>
        ) : (
          <ul className="mt-2 space-y-1">
            {brief.upcoming.map((event) => (
              <li key={`${event.date}-${event.title}`} className="text-body">
                <span className="tabular font-semibold">{shortDate(event.date)}</span> {event.title}
                <span className="text-small text-text-subtle"> · {event.sourceName}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </article>
  );
}

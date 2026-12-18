"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BellRing } from "lucide-react";

import { Button, Card, CardBody, CardHeader, useToast } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { fullDate } from "@/lib/format";
import type { Tenders } from "@/lib/types";

function closing(days: number): string {
  if (days <= 0) return "Closes today";
  if (days === 1) return "Closes tomorrow";
  return `Closes in ${days} days`;
}

/**
 * Open tenders from official registers that name what this business does,
 * soonest closing first. "Remind me" sends a reminder 7 and 2 days before
 * the closing date the buyer published. Markets without a verified
 * register say so.
 */
export function OpenTenders() {
  const client = useQueryClient();
  const toast = useToast();
  const data = useQuery({ queryKey: ["tenders"], queryFn: api.tenders });
  const remind = useMutation({
    mutationFn: api.tenderRemind,
    onMutate: async (id: number) => {
      const previous = client.getQueryData<Tenders>(["tenders"]);
      if (previous)
        client.setQueryData<Tenders>(["tenders"], {
          ...previous,
          items: previous.items.map((row) => (row.id === id ? { ...row, watching: !row.watching } : row)),
        });
      return previous;
    },
    onSuccess: (answer) => toast({ title: answer.message ?? "Saved", tone: "positive" }),
    onError: (_error, _id, previous) => {
      if (previous) client.setQueryData(["tenders"], previous);
      toast({ title: "That did not save.", tone: "negative" });
    },
  });
  const tenders = data.data;
  if (!tenders || !Array.isArray(tenders.items)) return null;
  const notes = tenders.coverage.filter((row) => row.note);

  return (
    <Card>
      <CardHeader
        title="Open tenders"
        help="From official procurement registers, matched on what you buy, your sector and the terms you watch. Closing dates are the buyer's."
      />
      <CardBody className="space-y-3">
        {notes.length > 0 && (
          <ul className="space-y-1 text-small text-text-muted">
            {notes.map((row) => (
              <li key={row.country}>{row.note}</li>
            ))}
          </ul>
        )}
        {tenders.items.length === 0 ? (
          <p className="text-small text-text-subtle">No open tender in your markets names what you do right now.</p>
        ) : (
          <ol className="divide-y divide-border">
            {tenders.items.map((row) => (
              <li key={row.id} className="flex flex-wrap items-start justify-between gap-3 py-3">
                <div className="min-w-0 flex-1 space-y-0.5">
                  <a href={row.url} target="_blank" rel="noopener noreferrer" className="font-medium text-text hover:underline">
                    {row.title}
                  </a>
                  <p className="text-small text-text-muted">
                    {row.buyer ?? "Buyer not named"}
                    {row.category ? ` · ${row.category}` : ""}
                  </p>
                  <p className="text-small">
                    <span className={row.daysLeft <= 7 ? "font-medium text-negative-text" : "text-text"}>
                      {closing(row.daysLeft)}
                    </span>
                    <span className="text-text-subtle"> · {fullDate(row.closesAt)} · matched on “{row.matchedTerm}” · {row.source}</span>
                  </p>
                </div>
                <Button size="sm" variant={row.watching ? "primary" : "ghost"} aria-pressed={row.watching} onClick={() => remind.mutate(row.id)}>
                  <BellRing className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                  {row.watching ? "Reminders on" : "Remind me"}
                </Button>
              </li>
            ))}
          </ol>
        )}
      </CardBody>
    </Card>
  );
}

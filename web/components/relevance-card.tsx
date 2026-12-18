"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { Button, Card, CardBody, CardHeader } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import type { Relevance } from "@/lib/types";

/**
 * Everything the reader muted, each with an undo, and how their Useful /
 * Not relevant answers weigh each matching rule. A rule is turned down
 * only by the reader's own answers, and a reset brings it back.
 */
export function RelevanceCard() {
  const client = useQueryClient();
  const status = useQuery({ queryKey: ["relevance"], queryFn: api.relevance });
  const set = (next: Relevance) => {
    client.setQueryData(["relevance"], next);
    void client.invalidateQueries({ queryKey: ["feed"] });
  };
  const undo = useMutation({ mutationFn: api.undoMute, onSuccess: set });
  const reset = useMutation({ mutationFn: api.resetRule, onSuccess: set });
  const data = status.data;
  if (!data || !Array.isArray(data.mutes)) return null;

  return (
    <Card>
      <CardHeader
        title="Muted and turned down"
        hint="What you asked not to see, and how your Useful and Not relevant answers weigh each rule."
      />
      <CardBody className="space-y-4">
        <div>
          <p className="text-overline uppercase text-text-subtle">Muted</p>
          {data.mutes.length === 0 ? (
            <p className="mt-1 text-small text-text-subtle">
              Nothing muted. Mark an item Not relevant in the feed to mute what brought it.
            </p>
          ) : (
            <ul className="mt-1 divide-y divide-border">
              {data.mutes.map((row) => (
                <li key={row.id} className="flex items-center justify-between gap-2 py-2 text-small">
                  <span className="min-w-0">
                    You muted <span className="font-medium text-text">{row.label}</span>{" "}
                    <span className="text-text-subtle">({row.kind})</span>
                  </span>
                  <Button size="sm" variant="ghost" onClick={() => undo.mutate(row.id)}>
                    Undo
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div>
          <p className="text-overline uppercase text-text-subtle">Your answers, rule by rule</p>
          {data.rules.length === 0 ? (
            <p className="mt-1 text-small text-text-subtle">No answers yet.</p>
          ) : (
            <ul className="mt-1 divide-y divide-border">
              {data.rules.map((row) => (
                <li key={row.reason} className="flex flex-wrap items-center justify-between gap-2 py-2 text-small">
                  <span className="min-w-0">
                    <span className="text-text">{row.label}</span>{" "}
                    <span className="tabular text-text-subtle">
                      {row.useful} useful, {row.notRelevant} not relevant
                    </span>
                    {row.turnedDown && <span className="ms-2 font-medium text-negative-text">Turned down</span>}
                  </span>
                  {row.turnedDown && (
                    <Button size="sm" variant="ghost" onClick={() => reset.mutate(row.reason)}>
                      Use it again
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          )}
          <p className="mt-2 text-min text-text-subtle">
            A rule is turned down once it has {data.minVotes} or more answers, mostly Not relevant. Nothing is
            learned beyond these counts.
          </p>
        </div>
      </CardBody>
    </Card>
  );
}

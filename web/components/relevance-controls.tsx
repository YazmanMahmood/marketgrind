"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ThumbsDown, ThumbsUp } from "lucide-react";
import { useState } from "react";

import { useToast } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { label } from "@/lib/format";
import type { MarketEvent } from "@/lib/types";

type Verdict = "useful" | "not_relevant" | null;
type Target = { kind: "topic" | "source" | "company"; value: string; name: string };

/** What a reader can mute from this item: its topic, source, and matched company. */
export function muteTargets(event: MarketEvent): Target[] {
  const targets: Target[] = [];
  if (event.topic) targets.push({ kind: "topic", value: event.topic, name: label(event.topic) });
  if (event.source?.id != null) targets.push({ kind: "source", value: String(event.source.id), name: event.source.name });
  if (event.matchReason === "company" && event.matchedValue)
    targets.push({ kind: "company", value: event.matchedValue, name: event.matchedValue });
  return targets;
}

/**
 * Useful / Not relevant on one item, and, once it is not relevant, the
 * offer to mute what made it arrive: its topic, its source, or the company
 * it matched on. Verdicts are counted per matching rule (app/users/relevance.py);
 * every mute is listed in Settings with an undo.
 */
export function RelevanceControls({ event }: { event: MarketEvent }) {
  const client = useQueryClient();
  const toast = useToast();
  const [verdict, setVerdict] = useState<Verdict>(event.feedback ?? null);

  const judge = useMutation({
    mutationFn: (next: Verdict) => api.setFeedback(event.id, next),
    onMutate: (next) => {
      const previous = verdict;
      setVerdict(next);
      return previous;
    },
    onError: (_error, _next, previous) => {
      setVerdict(previous ?? null);
      toast({ title: "That did not save.", tone: "negative" });
    },
    onSettled: () => client.invalidateQueries({ queryKey: ["relevance"] }),
  });

  const refresh = () => {
    void client.invalidateQueries({ queryKey: ["feed"] });
    void client.invalidateQueries({ queryKey: ["relevance"] });
  };
  const mute = useMutation({
    mutationFn: (target: Target) => api.mute(target.kind, target.value, target.name),
    onSuccess: (answer, target) => {
      const row = answer.mutes.find((m) => m.kind === target.kind && m.label === target.name);
      refresh();
      toast({
        title: `You muted ${target.name}`,
        tone: "positive",
        action: row
          ? { label: "Undo", onClick: () => void api.undoMute(row.id).then(refresh) }
          : undefined,
      });
    },
    onError: () => toast({ title: "That did not save.", tone: "negative" }),
  });

  const targets = muteTargets(event);
  const button = (value: Exclude<Verdict, null>, text: string, Icon: typeof ThumbsUp) => (
    <button
      type="button"
      aria-pressed={verdict === value}
      onClick={() => judge.mutate(verdict === value ? null : value)}
      className={cn(
        "inline-flex h-8 items-center gap-1.5 rounded-control border px-2.5 text-small transition-colors duration-150",
        verdict === value
          ? "border-text bg-text text-surface"
          : "border-border text-text-muted hover:bg-sunken hover:text-text"
      )}
    >
      <Icon className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
      {text}
    </button>
  );

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Was this relevant?">
        {button("useful", "Useful", ThumbsUp)}
        {button("not_relevant", "Not relevant", ThumbsDown)}
      </div>
      {verdict === "not_relevant" && targets.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 text-small text-text-muted">
          <span>Stop showing items about</span>
          {targets.map((target) => (
            <button
              key={target.kind}
              type="button"
              onClick={() => mute.mutate(target)}
              className="rounded-control border border-border px-2 py-1 text-text hover:bg-sunken"
            >
              {target.name}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

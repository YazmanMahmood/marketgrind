"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bookmark, Eye, X } from "lucide-react";
import Link from "next/link";

import { Button, useToast } from "@/components/ui/primitives";
import { ApiError, api } from "@/lib/api";
import { label } from "@/lib/format";
import type { SavedSearch } from "@/lib/types";

/** The feed URL a saved search reopens. */
export function searchHref(search: SavedSearch): string {
  const params = new URLSearchParams();
  if (search.query) params.set("q", search.query);
  for (const [key, value] of Object.entries(search.filters ?? {})) {
    if (value) params.set(key, value);
  }
  const query = params.toString();
  return query ? `/feed?${query}` : "/feed";
}

/** A name for the current search, from what it filters on. */
export function nameFor(query: string | undefined, filters: Record<string, string>): string {
  const parts = [query ? `“${query}”` : null, filters.topic ? label(filters.topic) : null,
    filters.urgency ? `${label(filters.urgency)} urgency` : null, filters.unread ? "unread" : null,
    filters.saved ? "saved" : null].filter(Boolean);
  return parts.join(", ").slice(0, 120) || "All items";
}

/**
 * Saved searches above the feed, and two buttons for the search in view:
 * keep it by name, or watch its words so items naming them reach the feed
 * from now on (the matcher's keyword rule, edited under Alerts as well).
 */
export function SavedSearches({
  query,
  filters,
  active,
}: {
  query?: string;
  filters: Record<string, string>;
  active: boolean;
}) {
  const client = useQueryClient();
  const toast = useToast();
  const saved = useQuery({ queryKey: ["saved-searches"], queryFn: api.savedSearches });
  const refresh = () => client.invalidateQueries({ queryKey: ["saved-searches"] });
  const save = useMutation({
    mutationFn: () => api.saveSearch({ name: nameFor(query, filters), query: query ?? null, filters }),
    onSuccess: () => {
      toast({ title: "Search saved", tone: "positive" });
      return refresh();
    },
  });
  const remove = useMutation({ mutationFn: api.deleteSavedSearch, onSuccess: refresh });
  const watch = useMutation({
    mutationFn: () => api.watchTerm(query ?? ""),
    onSuccess: (answer) => {
      toast({ title: answer.message, tone: "positive" });
      return client.invalidateQueries({ queryKey: ["feed"] });
    },
    onError: (error) =>
      toast({ title: error instanceof ApiError ? error.message : "That did not save.", tone: "negative" }),
  });
  const rows = Array.isArray(saved.data) ? saved.data : [];

  return (
    <div className="flex flex-wrap items-center gap-2">
      {rows.map((row) => (
        <span key={row.id} className="inline-flex items-center rounded-control border border-border bg-surface text-small">
          <Link href={searchHref(row)} className="px-2.5 py-1.5 text-text-muted hover:text-text">
            {row.name}
          </Link>
          <button
            type="button"
            aria-label={`Remove saved search ${row.name}`}
            onClick={() => remove.mutate(row.id)}
            className="grid h-8 w-8 place-items-center text-text-subtle hover:text-text"
          >
            <X className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
          </button>
        </span>
      ))}
      {active && (
        <Button size="sm" variant="ghost" onClick={() => save.mutate()} loading={save.isPending}>
          <Bookmark className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
          Save this search
        </Button>
      )}
      {query && query.trim().length >= 3 && (
        <Button size="sm" variant="ghost" onClick={() => watch.mutate()} loading={watch.isPending}>
          <Eye className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
          Watch “{query.trim()}”
        </Button>
      )}
    </div>
  );
}

"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Search, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import {
  Button,
  Card,
  CardBody,
  CardHeader,
  Badge,
  EmptyState,
  PageHeader,
  Segmented,
  SkeletonCard,
} from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { fullDate, label } from "@/lib/format";
import type { CompanyEntry } from "@/lib/types";

const WINDOW_LABELS: Record<number, string> = {
  30: "30 days",
  90: "3 months",
  180: "6 months",
  365: "1 year",
};

const RELATIONSHIPS = [
  { value: "competitor", label: "Competitor" },
  { value: "supplier", label: "Supplier" },
  { value: "customer", label: "Customer" },
  { value: "other", label: "Other" },
];

/**
 * Companies.
 *
 * Every company the collected reporting has named, most mentioned first,
 * whether or not anybody watches it. The competitors page is what this
 * reader chose; this is who the press is writing about, which is where the
 * next thing worth watching comes from.
 *
 * Each row carries only what the articles support: how often the name
 * appeared, when, and the latest piece. Sector, size and relationship are
 * not inferred. Watching asks the reader for the relationship, because a
 * supplier winning a contract reads differently from a rival winning one
 * and only they know which this is.
 */
function CompaniesPage() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const queryClient = useQueryClient();

  const q = params.get("q") || undefined;
  const days = Number(params.get("days") ?? "90") || 90;
  // "mine" unless asked otherwise: a weaving mill opened this page to four
  // refineries and a bank, named in a PSX round-up that had nothing to do
  // with cloth. Everyone the press named is still one click away.
  const scope = params.get("scope") === "all" ? "all" : "mine";
  const [draft, setDraft] = useState(q ?? "");

  const { data, isLoading, error } = useQuery({
    queryKey: ["companies", q, days, scope],
    queryFn: () => api.companies({ q, days, scope }),
  });

  const watch = useMutation({
    mutationFn: ({ name, relationship }: { name: string; relationship: string }) =>
      api.watchCompany(name, relationship),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["companies"] });
      queryClient.invalidateQueries({ queryKey: ["competitors"] });
    },
  });

  function update(patch: Record<string, string | number | undefined>) {
    const next = new URLSearchParams(params.toString());
    for (const [key, value] of Object.entries(patch)) {
      if (value === undefined || value === "") next.delete(key);
      else next.set(key, String(value));
    }
    const query = next.toString();
    router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
  }

  if (isLoading) return <SkeletonCard lines={6} />;
  if (error || !data) {
    return <EmptyState title="Could not load companies." description={(error as Error | null)?.message} />;
  }

  const watched = data.items.filter((item) => item.trackedId !== null).length;

  return (
    <div className="space-y-5">
      <PageHeader
        title="Companies"
        lede={
          <>
            {scope === "all"
              ? "Every company named in the reporting we collected, most mentioned first."
              : "Companies named in reporting that concerns your business, most mentioned first."}
            {data.items.length > 0 && (
              <>
                {" "}
                {data.items.length} in this period, {watched} of them on your watchlist.
              </>
            )}
          </>
        }
        action={
          <Segmented
            label="Period"
            options={(data.windowChoices.length ? data.windowChoices : [90]).map((choice) => ({
              value: choice,
              label: WINDOW_LABELS[choice] ?? `${choice} days`,
            }))}
            value={data.windowDays}
            onChange={(value) => update({ days: value })}
          />
        }
      />

      <Card>
        <CardBody className="flex flex-wrap items-center gap-2">
          <form
            onSubmit={(formEvent) => {
              formEvent.preventDefault();
              update({ q: draft.trim() || undefined });
            }}
            className="flex min-w-[14rem] flex-1 items-center gap-2 rounded-control border border-border px-2.5 py-1.5 focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-focus"
          >
            <Search className="h-3.5 w-3.5 shrink-0 text-text-subtle" aria-hidden="true" />
            <input
              value={draft}
              onChange={(inputEvent) => setDraft(inputEvent.target.value)}
              placeholder="Search by name"
              aria-label="Search companies"
              className="w-full bg-transparent text-body outline-none placeholder:text-text-subtle"
            />
            {draft && (
              <button
                type="button"
                aria-label="Clear search"
                onClick={() => {
                  setDraft("");
                  update({ q: undefined });
                }}
                className="text-text-subtle hover:text-text"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </form>
          <Segmented
            label="Which companies"
            size="xs"
            options={[
              { value: "mine", label: "Relevant to you" },
              { value: "all", label: "Everyone in the news" },
            ]}
            value={scope}
            onChange={(value) => update({ scope: value === "all" ? "all" : undefined })}
          />
          <Link href="/competitors" className="text-small text-text-subtle hover:text-text">
            Your watchlist →
          </Link>
        </CardBody>
      </Card>

      {data.items.length === 0 ? (
        <EmptyState
          title={q ? "No company by that name." : scope === "all" ? "No companies named yet." : "Nothing relevant named yet."}
          description={
            q
              ? "Only names the reporting actually used are here. Try a shorter form."
              : scope === "all"
                ? "A company appears here once an article we collected names it. A longer period may hold some."
                : "A company appears here once an article that reached you, or one about your sector, names it. Everyone in the news is one click away."
          }
        />
      ) : (
        <Card>
          <CardHeader
            title="In the news"
            help="Mentions are articles that named the company. Nothing about size, sector or ownership is inferred."
          />
          <CardBody className="p-0">
            <ul className="divide-y divide-border">
              {data.items.map((item) => (
                <CompanyRow
                  key={item.key}
                  item={item}
                  busy={watch.isPending && watch.variables?.name === item.name}
                  onWatch={(relationship) => watch.mutate({ name: item.name, relationship })}
                />
              ))}
            </ul>
          </CardBody>
        </Card>
      )}
    </div>
  );
}

function seenLine(item: CompanyEntry): string {
  if (!item.lastSeen) return "";
  if (!item.firstSeen || item.firstSeen === item.lastSeen) {
    return `Named ${fullDate(item.lastSeen)}`;
  }
  return `Named between ${fullDate(item.firstSeen)} and ${fullDate(item.lastSeen)}`;
}

function CompanyRow({
  item,
  busy,
  onWatch,
}: {
  item: CompanyEntry;
  busy: boolean;
  onWatch: (relationship: string) => void;
}) {
  const [choosing, setChoosing] = useState(false);

  return (
    <li className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 px-4 py-3">
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-body font-medium">{item.name}</span>
          <Badge>
            {item.mentions} mention{item.mentions === 1 ? "" : "s"}
          </Badge>
          {item.relationship && (
            <Badge tone="positive">watching as {label(item.relationship)}</Badge>
          )}
        </div>
        {item.latestTitle && item.latestArticleId && (
          <p className="mt-1 text-small text-text-muted">
            <Link href={`/feed/${item.latestArticleId}`} className="hover:underline">
              {item.latestTitle}
            </Link>
            {item.latestSource && <span className="text-text-subtle"> · {item.latestSource}</span>}
          </p>
        )}
        <p className="mt-0.5 text-min text-text-subtle">{seenLine(item)}</p>
      </div>

      <div className="flex shrink-0 items-center gap-2">
        {item.trackedId !== null ? (
          <Link href="/competitors" className="text-small text-text-subtle hover:text-text">
            On your watchlist
          </Link>
        ) : choosing ? (
          <>
            <Segmented
              label={`Relationship to ${item.name}`}
              size="xs"
              options={RELATIONSHIPS}
              value=""
              onChange={(relationship) => {
                setChoosing(false);
                onWatch(relationship);
              }}
            />
            <Button variant="ghost" onClick={() => setChoosing(false)}>
              Cancel
            </Button>
          </>
        ) : (
          <Button variant="secondary" disabled={busy} onClick={() => setChoosing(true)}>
            {busy ? "Adding…" : "Watch"}
          </Button>
        )}
      </div>
    </li>
  );
}

export default function Page() {
  return (
    <Suspense fallback={<SkeletonCard lines={6} />}>
      <CompaniesPage />
    </Suspense>
  );
}

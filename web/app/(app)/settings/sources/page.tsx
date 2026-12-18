"use client";

import { useQuery } from "@tanstack/react-query";
import { Search, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import {
  Card,
  CardBody,
  CardHeader,
  Badge,
  EmptyState,
  PageHeader,
  Segmented,
  SkeletonCard,
  Kpi,
} from "@/components/ui/primitives";
import type { BadgeTone } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { ago, fullDate, label } from "@/lib/format";
import type { SourceEntry } from "@/lib/types";

const WINDOW_LABELS: Record<number, string> = {
  30: "30 days",
  90: "3 months",
  180: "6 months",
  365: "1 year",
};

type Show = "on" | "all";

/**
 * What each state means to a reader, and how it is coloured. The words
 * are the API's; this only decides what a reader sees for each.
 */
const STATE: Record<string, { label: string; tone: BadgeTone; explain: string }> = {
  reading: { label: "reading", tone: "positive", explain: "produced something new recently" },
  quiet: { label: "quiet", tone: "attention", explain: "reachable, but nothing new lately" },
  failing: { label: "failing", tone: "negative", explain: "the last attempts to read it failed" },
  unreachable: { label: "unreachable", tone: "negative", explain: "it refuses us, or has no usable feed" },
  not_yet_read: { label: "not yet read", tone: "neutral", explain: "listed, never read so far" },
  off: { label: "off", tone: "neutral", explain: "not collected right now" },
};

/**
 * Sources.
 *
 * Which publications the product reads, how each is doing in one word,
 * and the two counts that matter to a reader: what it published in the
 * period, and how much of that reached them. A source that published two
 * hundred pieces of which three matched is doing its job; a source that
 * has gone quiet looks healthy on every other measure, which is why
 * "quiet" is its own word here.
 *
 * Switched-off sources are listed but hidden by default: forty-eight rows
 * of "off" would bury the eight that are read. No credibility figure is
 * shown, because it is a number we assigned, not one we measured.
 */
function SourcesPage() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();

  const q = params.get("q") || undefined;
  const days = Number(params.get("days") ?? "90") || 90;
  const show: Show = params.get("show") === "all" ? "all" : "on";
  const [draft, setDraft] = useState(q ?? "");

  const { data, isLoading, error } = useQuery({
    queryKey: ["sources", q, days],
    queryFn: () => api.sources({ q, days }),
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
    return <EmptyState title="Could not load sources." description={(error as Error | null)?.message} />;
  }

  const visible = show === "all" ? data.items : data.items.filter((item) => item.state !== "off");
  const hidden = data.items.length - visible.length;

  return (
    <div className="space-y-5">
      <PageHeader
        title="Sources"
        lede="The publications we read for you, and how each is doing."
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

      <div className="grid gap-3 sm:grid-cols-3">
        <Kpi label="Being read" value={String(data.summary.collecting)} caption={`of ${data.summary.total} listed`} />
        <Kpi
          label="Reached you"
          value={String(data.summary.reachedFrom)}
          caption={`sources with a match in ${WINDOW_LABELS[data.windowDays] ?? `${data.windowDays} days`}`}
        />
        <Kpi
          label="Quiet"
          value={String(data.summary.quiet)}
          caption={`nothing new for ${data.silentAfterDays} days or more`}
        />
      </div>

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
              placeholder="Search by name or domain"
              aria-label="Search sources"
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
          <Segmented<Show>
            label="Which sources"
            size="xs"
            options={[
              { value: "on", label: "Being read" },
              { value: "all", label: `All ${data.summary.total}` },
            ]}
            value={show}
            onChange={(value) => update({ show: value === "all" ? "all" : undefined })}
          />
        </CardBody>
      </Card>

      {visible.length === 0 ? (
        <EmptyState
          title={q ? "No source by that name." : "Nothing is being read."}
          description={
            q
              ? "Try part of the name or the domain."
              : hidden > 0
                ? `${hidden} source${hidden === 1 ? " is" : "s are"} listed but switched off.`
                : "No sources are listed yet."
          }
        />
      ) : (
        <Card>
          <CardHeader
            title={show === "all" ? "Every source" : "Being read"}
            help="Sources that reached you come first. Published is everything a source put out in the period; reached is how much of that matched you."
          />
          <CardBody className="p-0">
            <ul className="divide-y divide-border">
              {visible.map((item) => (
                <SourceRow key={item.id} item={item} />
              ))}
            </ul>
          </CardBody>
        </Card>
      )}

      {show === "on" && hidden > 0 && visible.length > 0 && (
        <p className="text-small text-text-subtle">
          {hidden} more source{hidden === 1 ? " is" : "s are"} listed but switched off.{" "}
          <button
            type="button"
            className="underline hover:text-text"
            onClick={() => update({ show: "all" })}
          >
            Show all {data.summary.total}
          </button>
        </p>
      )}
    </div>
  );
}

function SourceRow({ item }: { item: SourceEntry }) {
  const state = STATE[item.state] ?? { label: item.state, tone: "neutral" as BadgeTone, explain: "" };

  return (
    <li className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 px-4 py-3">
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-body font-medium">{item.name}</span>
          <Badge tone={state.tone}>{state.label}</Badge>
          <span className="text-min text-text-subtle">{item.domain}</span>
        </div>
        <p className="mt-0.5 text-min text-text-subtle">
          Tier {item.tier} · {label(item.category)} · {label(item.language)} · {item.method.toUpperCase()}
          {state.explain && <> · {state.explain}</>}
          {item.lastNewItemAt && (
            <>
              {" "}
              · last new item <span title={fullDate(item.lastNewItemAt)}>{ago(item.lastNewItemAt)}</span>
            </>
          )}
        </p>
        {item.latestTitle && item.latestArticleId && (
          <p className="mt-1 text-small text-text-muted">
            Latest for you:{" "}
            <Link href={`/feed/${item.latestArticleId}`} className="hover:underline">
              {item.latestTitle}
            </Link>
            {item.latestPublishedAt && (
              <span className="text-text-subtle"> · {fullDate(item.latestPublishedAt)}</span>
            )}
          </p>
        )}
      </div>
      <dl className="flex shrink-0 gap-4 text-end">
        <div>
          <dt className="text-min text-text-subtle">published</dt>
          <dd className="text-body tabular-nums">{item.published}</dd>
        </div>
        <div>
          <dt className="text-min text-text-subtle">reached you</dt>
          <dd className="text-body font-medium tabular-nums">{item.reached}</dd>
        </div>
      </dl>
    </li>
  );
}

export default function Page() {
  return (
    <Suspense fallback={<SkeletonCard lines={6} />}>
      <SourcesPage />
    </Suspense>
  );
}

"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { TopicBreakdownChart } from "@/components/charts";
import {
  Button,
  Card,
  CardBody,
  CardHeader,
  Chip,
  Empty,
  PageHeader,
  Segmented,
  Skeleton,
} from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { fullDate, titleCase } from "@/lib/format";
import type { Cited, MarketEvidence } from "@/lib/types";

const WINDOW_LABELS: Record<number, string> = {
  30: "30 days",
  90: "3 months",
  180: "6 months",
  365: "1 year",
};

/**
 * Market Analysis.
 *
 * The reader's window as a whole. The count: what reached them, by topic.
 * The evidence: every matched article, numbered, with the figures read out
 * of it and the cost band the estimator put on it. The brief: themes, what
 * each means for this business, and what to watch -- written by a model
 * from the numbered evidence, every claim citing numbers, uncited claims
 * demoted to gaps before they get here. Click a number to highlight the
 * item it rests on.
 */
function MarketAnalysisPage() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const queryClient = useQueryClient();
  const days = Number(params.get("days") ?? "90") || 90;
  const [focus, setFocus] = useState<number | null>(null);

  const { data, isLoading, error } = useQuery({
    queryKey: ["market-analysis", days],
    queryFn: () => api.marketAnalysis({ days }),
  });

  const write = useMutation({
    mutationFn: () => api.writeMarketAnalysis(days),
    onSuccess: (fresh) => queryClient.setQueryData(["market-analysis", days], fresh),
  });

  if (isLoading) return <Skeleton className="h-96" />;
  if (error || !data) {
    return <Empty title="Could not load the analysis." hint={(error as Error | null)?.message} />;
  }

  const topics = new Map<string, { count: number; urgent: number }>();
  for (const item of data.items) {
    if (!item.topic) continue;
    const row = topics.get(item.topic) ?? { count: 0, urgent: 0 };
    row.count += 1;
    if (item.urgency === "high") row.urgent += 1;
    topics.set(item.topic, row);
  }
  const topicRows = Array.from(topics, ([topic, row]) => ({
    topic,
    label: titleCase(topic),
    ...row,
  }));

  return (
    <div className="space-y-5">
      <PageHeader
        title="Market Analysis"
        lede="What reached your business in the period, numbered, and a brief that cites those numbers and nothing else: the themes, what each means for you, and what to watch."
        action={
          <Segmented
            label="Period"
            options={(data.windowChoices.length ? data.windowChoices : [90]).map((choice) => ({
              value: choice,
              label: WINDOW_LABELS[choice] ?? `${choice} days`,
            }))}
            value={data.windowDays}
            onChange={(value) => {
              const next = new URLSearchParams(params.toString());
              next.set("days", String(value));
              router.replace(`${pathname}?${next.toString()}`, { scroll: false });
            }}
          />
        }
      />

      {data.items.length === 0 ? (
        <Empty title="Nothing reached you in this period." hint={data.limitation} />
      ) : (
        <>
          {topicRows.length > 0 && (
            <Card>
              <CardHeader
                title="What reached you, by topic"
                hint="A count of matched items. The solid part was marked urgent. Click a bar to open the feed on it."
              />
              <CardBody className="py-2">
                <TopicBreakdownChart
                  rows={topicRows}
                  onSelect={(topic) => router.push(`/feed?topic=${encodeURIComponent(topic)}`)}
                />
              </CardBody>
            </Card>
          )}

          <Card>
            <CardHeader
              title="The brief"
              hint={
                data.written
                  ? "Every claim cites evidence by number. Anything the model wrote without a source we hold was moved to the gaps."
                  : "Written on request from the numbered evidence below, and kept for a fortnight."
              }
              action={
                !data.written && (
                  <Button
                    variant="primary"
                    onClick={() => write.mutate()}
                    disabled={write.isPending || !data.modelAvailable}
                    title={data.modelAvailable ? undefined : "Needs a Gemini key"}
                  >
                    {write.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                    {write.isPending ? "Writing…" : "Write the brief"}
                  </Button>
                )
              }
            />
            <CardBody className="space-y-4">
              {data.limitation && !data.written && (
                <p className="text-sm text-ink-muted">{data.limitation}</p>
              )}
              {!data.modelAvailable && !data.written && (
                <p className="text-xs text-ink-subtle">
                  The brief needs Gemini, which is not configured on this deployment. The
                  count and the evidence do not.
                </p>
              )}
              {write.isError && (
                <p role="alert" className="text-sm text-terracotta-ink">
                  {(write.error as Error).message}
                </p>
              )}
              {data.written && (
                <>
                  {data.overall && <p className="text-sm">{data.overall}</p>}
                  <Section title="Themes" rows={data.themes} onCite={setFocus} />
                  <Section title="What it means for you" rows={data.effects} onCite={setFocus} />
                  <Section title="Worth watching" rows={data.watch} onCite={setFocus} />
                  {data.gaps.length > 0 && (
                    <div className="border-t border-line pt-3">
                      <p className="mb-1 text-2xs tracking-wide text-ink-subtle uppercase">
                        What this evidence cannot tell you
                      </p>
                      <ul className="list-disc space-y-0.5 pl-4 text-xs text-ink-muted">
                        {data.gaps.map((gap, index) => (
                          <li key={index}>{gap}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  <p className="text-2xs text-ink-subtle">
                    Written by a model from the evidence below and nothing else. It is a
                    reading, not a finding; the numbers are how you check it.
                  </p>
                </>
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              title="The evidence"
              hint="Every matched item in the period, numbered, with the figures read out of it and the cost band put on it for your business where there is one."
            />
            <CardBody className="p-0">
              <ol className="divide-y divide-line">
                {data.items.map((item) => (
                  <EvidenceLine
                    key={item.index}
                    item={item}
                    focused={focus === item.index}
                    dimmed={focus !== null && focus !== item.index}
                  />
                ))}
              </ol>
            </CardBody>
          </Card>
        </>
      )}
    </div>
  );
}

function Section({
  title,
  rows,
  onCite,
}: {
  title: string;
  rows: Cited[];
  onCite: (index: number) => void;
}) {
  if (rows.length === 0) return null;
  return (
    <div>
      <p className="mb-1 text-2xs tracking-wide text-ink-subtle uppercase">{title}</p>
      <ul className="space-y-1.5">
        {rows.map((row, index) => (
          <li key={index} className="text-sm">
            {row.title && <span className="font-medium">{row.title}. </span>}
            {row.text}{" "}
            {row.refs.map((ref) => (
              <button
                key={ref}
                type="button"
                onClick={() => onCite(ref)}
                className="tabular ml-0.5 rounded-sm border border-line px-1 text-2xs text-ink-subtle hover:border-olive hover:text-ink"
                title="Show the evidence"
              >
                {ref}
              </button>
            ))}
          </li>
        ))}
      </ul>
    </div>
  );
}

function EvidenceLine({
  item,
  focused,
  dimmed,
}: {
  item: MarketEvidence;
  focused: boolean;
  dimmed: boolean;
}) {
  return (
    <li
      className={cn(
        "px-4 py-3 transition-colors",
        focused ? "bg-olive-soft" : dimmed ? "opacity-60" : ""
      )}
    >
      <div className="flex flex-wrap items-center gap-2 text-2xs text-ink-subtle">
        <span className="tabular rounded-sm border border-line px-1">{item.index}</span>
        {item.urgency === "high" && <Chip tone="cost">urgent</Chip>}
        {item.topic && <Chip>{titleCase(item.topic)}</Chip>}
        <span>{item.sourceName}</span>
        <span aria-hidden="true">·</span>
        <span>{fullDate(item.publishedAt)}</span>
      </div>
      <Link
        href={`/feed/${item.articleId}`}
        className="mt-1 block text-sm font-medium hover:underline"
      >
        {item.title}
      </Link>
      {item.summary && <p className="mt-0.5 text-xs text-ink-muted">{item.summary}</p>}
      {(item.figures.length > 0 || item.band) && (
        <p className="tabular mt-1 text-2xs text-ink-subtle">
          {item.figures.join(" · ")}
          {item.band && (
            <span className={cn(item.figures.length > 0 && "ml-2", "font-medium text-ink")}>
              {item.band}
            </span>
          )}
        </p>
      )}
      {item.why && <p className="mt-0.5 text-2xs text-ink-subtle">{item.why}</p>}
    </li>
  );
}

export default function Page() {
  return (
    <Suspense fallback={<Skeleton className="h-96" />}>
      <MarketAnalysisPage />
    </Suspense>
  );
}

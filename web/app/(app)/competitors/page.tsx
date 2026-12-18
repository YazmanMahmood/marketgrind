"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  createColumnHelper,
  flexRender,
  rowSortingFeature,
  useTable,
  type SortingState,
} from "@tanstack/react-table";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { ActivityStripChart } from "@/components/charts";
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
import { SocialPanel } from "@/components/social-panel";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { fullDate, titleCase } from "@/lib/format";
import type { Competitor } from "@/lib/types";

/**
 * Competitor intelligence.
 *
 * Two rules from the backend are load-bearing in this interface, and both are
 * easy to break by accident:
 *
 *   **A suggestion is a question.** Anything with `status: "suggested"` is
 *   rendered in its own panel, phrased as a question, with the reason beside
 *   it and a way to say no. It never appears in the comparison table, is
 *   never counted, and carries no claim about the company.
 *
 *   **A claim shows its evidence.** Every development prints the sentence it
 *   was read from and links the article. An assessment — our reading rather
 *   than a quote — is labelled as one.
 *
 * The comparison table has no revenue, market-share or pricing column,
 * because there is no evidence for those. A column invites a value.
 */
export default function CompetitorsPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [sorting, setSorting] = useState<SortingState>([
    { id: "developmentCount", desc: true },
  ]);

  // The window and order live in the query key, so changing either refetches
  // rather than filtering what is already here. The server decides what is
  // in range; filtering client-side would quietly show a different answer
  // from the one the limitation sentence is describing.
  const [days, setDays] = useState(90);
  const [order, setOrder] = useState("newest");

  // Which company the timeline is narrowed to, if any. This one *is*
  // client-side, and honestly so: it hides rows the server sent rather than
  // asking for different ones, the chip says whose are showing, and the
  // limitation sentence is never shown for a narrowed list.
  const [only, setOnly] = useState<number | null>(null);

  const { data, isLoading, error } = useQuery({
    queryKey: ["competitors", days, order],
    queryFn: () => api.competitors(days, order),
  });

  // Confirming or dismissing a company changes who is watched, and four
  // other pages repeat that: the overview's competitor tiles, the feed
  // (the matcher's first rule is "a company you track"), the companies
  // list, and the competitive analysis, all cached for a minute with no
  // refetch on focus. A reader who confirmed a competitor and then opened
  // the overview to see it would otherwise find it missing.
  const invalidate = () =>
    Promise.all(
      [["competitors"], ["overview"], ["feed"], ["companies"], ["competitive-analysis"]].map(
        (queryKey) => queryClient.invalidateQueries({ queryKey })
      )
    );

  const decide = useMutation({
    mutationFn: ({ id, confirm }: { id: number; confirm: boolean }) =>
      api.decideCompetitor(id, confirm),
    onSuccess: invalidate,
  });

  const suggest = useMutation({
    mutationFn: api.suggestCompetitors,
    onSuccess: invalidate,
  });

  // TanStack Table v9. Features are opted into explicitly rather than by
  // importing a `getXRowModel()` for each, and the row models themselves
  // default to the built-ins, so only the sorting feature is named here. The
  // v8 shape -- `useReactTable` with `getCoreRowModel()` -- does not exist.
  const columns = useColumns();
  const table = useTable<typeof FEATURES, Competitor>({
    features: FEATURES,
    data: data?.confirmed ?? [],
    columns,
    state: { sorting },
    onSortingChange: setSorting,
  });

  if (isLoading) return <Skeleton className="h-96" />;
  if (error) {
    return <Empty title="Could not load competitors." hint={(error as Error).message} />;
  }
  if (!data) return null;

  const onlyName = data.confirmed.find((row) => row.id === only)?.name ?? null;
  const shown =
    only === null
      ? data.developments
      : data.developments.filter((development) => development.companyId === only);

  return (
    <div className="space-y-5">
      <PageHeader
        title="Competitors"
        lede="What the companies you watch did, with the sentence it came from."
        action={
          data.discoveryAvailable && (
            <Button
              variant="secondary"
              onClick={() => suggest.mutate()}
              disabled={suggest.isPending}
            >
              {suggest.isPending ? "Looking…" : "Suggest some for me"}
            </Button>
          )
        }
      />

      {/* ------------------------------------------------------ suggestions */}
      {data.suggested.length > 0 && (
        <Card>
          <CardHeader
            title="Are these your competitors?"
            help="Suggested from your industry and city. Nothing is watched until you say so."
          />
          <CardBody className="space-y-3">
            {data.suggested.map((company) => (
              <div
                key={company.id}
                className="flex flex-wrap items-start justify-between gap-3 border-b border-border pb-3 last:border-b-0 last:pb-0"
              >
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-body font-medium">{company.name}</span>
                    {company.competitorType !== "unknown" && (
                      <Chip>{titleCase(company.competitorType)}</Chip>
                    )}
                    {/*
                      The legend below explains "Your size" and "Market
                      leader"; the cards did not show either, so a reader
                      read a key to marks that were nowhere on the page.
                    */}
                    {company.scale === "peer" && <Chip>Your size</Chip>}
                    {company.scale === "major" && <Chip tone="caution">Market leader</Chip>}
                    {/*
                      The distinction the whole feature rests on. A cited name
                      can be checked by opening the article; an unverified one
                      is the model's recall and says so, in the same place a
                      reader is deciding whether to trust it.
                    */}
                    {company.evidenceLevel === "observed" ? (
                      <Chip tone="saving">seen in our sources</Chip>
                    ) : company.evidenceLevel === "verified" ? (
                      <Chip tone="saving">verified on their website</Chip>
                    ) : (
                      <Chip tone="caution">unverified</Chip>
                    )}
                    {company.confidence !== null && (
                      <span className="tabular text-min text-text-subtle">
                        {Math.round(company.confidence * 100)}% overlap
                      </span>
                    )}
                  </div>
                  {company.suggestionNote && (
                    <p className="mt-0.5 text-small text-text-muted">
                      {company.suggestionNote}
                    </p>
                  )}
                  {company.evidenceLevel === "observed" && company.evidenceArticleId ? (
                    <p className="mt-1 text-min text-text-subtle">
                      Named in{" "}
                      <Link
                        href={`/feed/${company.evidenceArticleId}`}
                        className="underline hover:text-text"
                      >
                        {company.evidenceSnippet ?? "an article we collected"}
                      </Link>
                    </p>
                  ) : company.evidenceLevel === "verified" && company.evidenceUrl ? (
                    <p className="mt-1 text-min text-text-subtle">
                      Found by a web search; their own site names them:{" "}
                      <a
                        href={company.evidenceUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="underline hover:text-text"
                      >
                        {company.evidenceSnippet ?? company.evidenceUrl}
                      </a>
                    </p>
                  ) : (
                    <p className="mt-1 text-min text-text-subtle">
                      Not verified: suggested from the model&rsquo;s general knowledge. We
                      have no article and no website of theirs. Check it before watching it.
                    </p>
                  )}
                </div>
                <div className="flex shrink-0 gap-2">
                  <Button
                    variant="secondary"
                    onClick={() => decide.mutate({ id: company.id, confirm: true })}
                    disabled={decide.isPending}
                  >
                    Watch
                  </Button>
                  <Button
                    variant="ghost"
                    onClick={() => decide.mutate({ id: company.id, confirm: false })}
                    disabled={decide.isPending}
                  >
                    Not a competitor
                  </Button>
                </div>
              </div>
            ))}
            <p className="text-min leading-relaxed text-text-subtle">
              Ones marked <Chip>Your size</Chip> are companies you realistically win
              or lose work against. <Chip tone="caution">Market leader</Chip> means a
              company worth knowing about — their pricing sets the ceiling and their
              service failures are your opportunity — but not somebody you are bidding
              against. Both are suggestions until you confirm them.
            </p>
            <p className="text-min leading-relaxed text-text-subtle">
              Candidates marked <em>Seen in our sources</em> were named in articles we
              collected, and the link shows which. Ones marked{" "}
              <em>Verified on their website</em> were found by a web search and their
              own site, which we fetched, names them. Ones marked <em>Unverified</em>{" "}
              came from the model&rsquo;s own knowledge because neither gave us a name
              — they may well be real, but nothing of ours stands behind them. We have
              made no claim about any of them: not their size, their customers, nor
              what they have been doing.
            </p>
          </CardBody>
        </Card>
      )}

      {/* ------------------------------------------------------- comparison */}
      {data.confirmed.length === 0 ? (
        <Empty
          title="Not watching anyone yet."
          hint="Confirm a suggestion above, or add a competitor from your business profile."
        />
      ) : (
        <Card>
          <CardHeader
            title="Side by side"
            help="Only what an article has actually said. Nothing inferred. Click a row to narrow the timeline below to that company."
          />
          <CardBody className="overflow-x-auto p-0">
            <table className="w-full text-body">
              <thead>
                {table.getHeaderGroups().map((headerGroup) => (
                  <tr key={headerGroup.id} className="border-b border-border">
                    {headerGroup.headers.map((header) => (
                      <th
                        key={header.id}
                        onClick={header.column.getToggleSortingHandler()}
                        className="cursor-pointer px-4 py-2 text-left text-min font-medium uppercase tracking-[0.07em] text-text-subtle select-none hover:text-text"
                      >
                        {flexRender(
                          header.column.columnDef.header,
                          header.getContext()
                        )}
                        {{ asc: " ↑", desc: " ↓" }[
                          header.column.getIsSorted() as string
                        ] ?? ""}
                      </th>
                    ))}
                  </tr>
                ))}
              </thead>
              <tbody>
                {table.getRowModel().rows.map((row) => {
                  const selected = row.original.id === only;
                  return (
                    <tr
                      key={row.id}
                      tabIndex={0}
                      aria-selected={selected}
                      onClick={() => setOnly(selected ? null : row.original.id)}
                      onKeyDown={(keyEvent) => {
                        if (keyEvent.key === "Enter" || keyEvent.key === " ") {
                          keyEvent.preventDefault();
                          setOnly(selected ? null : row.original.id);
                        }
                      }}
                      className={cn(
                        "cursor-pointer border-b border-border transition-colors last:border-b-0",
                        selected ? "bg-positive-soft" : "hover:bg-sunken"
                      )}
                    >
                      {row.getAllCells().map((cell) => (
                        <td key={cell.id} className="px-4 py-2.5 align-top">
                          {flexRender(cell.column.columnDef.cell, cell.getContext())}
                        </td>
                      ))}
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <p className="px-4 py-3 text-min text-text-subtle">
              There is no revenue, market share or pricing column because we have no
              evidence for them. We would rather leave a column out than fill it with
              a figure nobody published.
            </p>
          </CardBody>
        </Card>
      )}

      {/* -------------------------------------------------------- in time */}
      {/*
        The same developments as the list below, laid out by when they
        happened. Only drawn when there is something to place: a strip with
        the company names and no marks says less than the limitation
        sentence the list already carries.
      */}
      {data.developments.length > 0 && (
        <Card>
          <CardHeader
            title="When they moved"
            help="One mark per reported development, placed on the day it happened. A hollow mark is our reading of an article rather than something it said. Click one to open the article."
          />
          <CardBody className="py-2">
            <ActivityStripChart
              companies={data.confirmed.map((row) => row.name)}
              marks={data.developments
                .filter((development) => development.companyName && development.occurredOn)
                .map((development) => ({
                  id: development.articleId,
                  company: development.companyName!,
                  date: development.occurredOn!,
                  kind: development.kind,
                  headline: development.headline,
                  verification: development.verification,
                }))}
              onSelect={(articleId) => router.push(`/feed/${articleId}`)}
            />
          </CardBody>
        </Card>
      )}

      {/* ------------------------------------------------------ developments */}
      {/*
        Rendered whether or not there is anything in it. It used to be hidden
        behind `developments.length > 0`, so a reader who had just confirmed
        six competitors saw the card vanish — which reads as a broken page,
        not as "we hold nothing about them". The limitation below says which.
      */}
      <Card>
        <CardHeader
          title="What they have been doing"
          help="Each line is what an article said, with the sentence it came from."
          action={
            <div className="flex flex-wrap items-center justify-end gap-2">
              <Segmented
                label="How far back"
                size="xs"
                options={(data.windowChoices?.length ? data.windowChoices : [90]).map(
                  (choice) => ({
                    value: choice,
                    label: WINDOW_LABELS[choice] ?? `${choice} days`,
                  })
                )}
                value={days}
                onChange={setDays}
              />
              <Segmented
                label="Order"
                size="xs"
                options={[
                  { value: "newest", label: "Newest first" },
                  { value: "oldest", label: "Oldest first" },
                ]}
                value={order}
                onChange={setOrder}
              />
            </div>
          }
        />
        <CardBody className="divide-y divide-border">
          {onlyName && (
            <p className="flex flex-wrap items-center gap-2 pb-3 text-small text-text-muted">
              <Chip tone="saving">{onlyName} only</Chip>
              <span>
                {shown.length} of {data.developments.length} in this period
              </span>
              <button
                type="button"
                onClick={() => setOnly(null)}
                className="underline-offset-2 hover:text-text hover:underline"
              >
                Show everyone
              </button>
            </p>
          )}
          {data.developments.length === 0 ? (
            <p className="text-body text-text-muted">
              {data.developmentsLimitation ||
                "Nothing reported in this period."}
            </p>
          ) : shown.length === 0 ? (
            <p className="pt-3 text-body text-text-muted">
              Nothing reported about {onlyName} in this period.
            </p>
          ) : (
            shown.map((development) => (
              <div key={development.id} className="rise py-3 first:pt-0 last:pb-0">
                <div className="flex flex-wrap items-center gap-2">
                  {only === null && development.companyName && (
                    <span className="text-body font-medium">{development.companyName}</span>
                  )}
                  <Chip>{titleCase(development.kind)}</Chip>
                  {development.verification === "assessed" && (
                    <Chip tone="caution">our reading, not a quote</Chip>
                  )}
                  <span className="text-min text-text-subtle">
                    {fullDate(development.occurredOn)}
                  </span>
                </div>
                <p className="mt-1 text-body">{development.headline}</p>
                {development.evidence && (
                  <p className="mt-1 border-l-2 border-border pl-3 text-small italic text-text-muted">
                    “{development.evidence}”
                  </p>
                )}
                <p className="mt-1 text-min text-text-subtle">
                  <Link
                    href={`/feed/${development.articleId}`}
                    className="hover:underline"
                  >
                    {development.sourceName ?? "source"}
                  </Link>
                </p>
              </div>
            ))
          )}
        </CardBody>
      </Card>

      {/* ------------------------------------------------------------ social */}
      {data.confirmed.length > 0 && (
        <div className="space-y-4">
          {data.confirmed.map((row) => (
            <SocialPanel
              key={row.id}
              companyId={row.id}
              companyName={row.name}
            />
          ))}
        </div>
      )}
    </div>
  );
}

// v9 parameterises the helper by the feature set as well as the row type, so
// the feature list is declared once and shared with `useTable` below.
const FEATURES = { rowSortingFeature };
const helper = createColumnHelper<typeof FEATURES, Competitor>();

function useColumns() {
  // `helper.columns` rather than a bare array: it preserves each column's
  // own value type through a variadic tuple instead of widening the array
  // to a union, which v9's table generics then reject.
  return helper.columns([
    helper.accessor("name", {
      header: "Company",
      cell: (info) => (
        <span>
          <span className="font-medium">{info.getValue()}</span>
          {/*
            The weekly check's notes: a site gone for three weeks, a domain
            that now redirects elsewhere, a page that no longer says the
            name, a company out of the news for half a year. Said here,
            beside the name, and nothing is removed on the strength of it.
          */}
          {(info.row.original.flags ?? []).length > 0 && (
            <span className="mt-0.5 block text-min text-negative-text">
              {info.row.original.flags.join(" · ")}
            </span>
          )}
        </span>
      ),
    }),
    helper.accessor("relationship", {
      header: "Relationship",
      cell: (info) => (
        <span className="text-text-muted">{titleCase(info.getValue())}</span>
      ),
    }),
    // Whether the reader is actually in this fight. A separate question from
    // the relationship, and the one that decides whether a row is worth
    // their attention: a six-van courier and Pakistan Post are both
    // logistics, and only one of them takes work off the other.
    helper.accessor("scale", {
      header: "Rival",
      cell: (info) =>
        info.getValue() === "peer" ? (
          <Chip>Your size</Chip>
        ) : info.getValue() === "major" ? (
          <Chip tone="caution">Market leader</Chip>
        ) : (
          <span className="text-text-subtle">Not classified</span>
        ),
    }),
    helper.accessor("sector", {
      header: "Sector",
      cell: (info) =>
        info.getValue() ?? <span className="text-text-subtle">Not recorded</span>,
    }),
    helper.accessor("mentions", {
      header: "Mentions",
      cell: (info) => <span className="tabular">{info.getValue()}</span>,
    }),
    helper.accessor("developmentCount", {
      header: "Developments",
      cell: (info) => <span className="tabular">{info.getValue()}</span>,
    }),
    helper.accessor("latest", {
      header: "Most recent",
      enableSorting: false,
      cell: (info) => {
        const latest = info.getValue();
        if (!latest) return <span className="text-text-subtle">Nothing reported</span>;
        return (
          <span>
            {latest.headline}
            <span className="ml-1.5 text-min text-text-subtle">
              {fullDate(latest.occurredOn)}
            </span>
          </span>
        );
      },
    }),
  ]);
}

/** How a window reads to somebody, rather than as a number of days. */
const WINDOW_LABELS: Record<number, string> = {
  7: "Last week",
  30: "Last month",
  90: "Last 3 months",
  180: "Last 6 months",
  365: "Last year",
};

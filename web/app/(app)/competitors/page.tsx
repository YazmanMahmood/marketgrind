"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  createColumnHelper,
  flexRender,
  rowSortingFeature,
  useTable,
  type SortingState,
} from "@tanstack/react-table";
import { ArrowDown, ArrowUp, Users } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { ActivityStripChart } from "@/components/charts";
import { QuickAdd } from "@/components/quick-add";
import { SocialPanel } from "@/components/social-panel";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  EvidenceQuote,
  Input,
  PageHeader,
  Segmented,
  SkeletonCard,
  SkeletonTable,
  Tooltip,
  useToast,
} from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { fullDate, label } from "@/lib/format";
import type { Competitor, Competitors } from "@/lib/types";

/**
 * Competitors.
 *
 * Two rules from the backend are load-bearing here, and both are easy to
 * break by accident:
 *
 *   **A suggestion is a question.** Anything with `status: "suggested"` is
 *   rendered in its own panel, phrased as a question, with the reason
 *   beside it and a way to say no. It never appears in the table, is never
 *   counted, and carries no claim about the company.
 *
 *   **A claim shows its evidence.** Every development prints the sentence
 *   it was read from and links the article. An assessment, our reading
 *   rather than a quote, is labelled as one.
 *
 * The table has no revenue, market-share or pricing column, because there
 * is no evidence for those. A column invites a value.
 */
export default function CompetitorsPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const toast = useToast();
  const [sorting, setSorting] = useState<SortingState>([{ id: "developmentCount", desc: true }]);

  // The window and order live in the query key, so changing either
  // refetches rather than filtering what is already here. The server
  // decides what is in range.
  const [days, setDays] = useState(90);
  const [order, setOrder] = useState("newest");

  // Which company the timeline is narrowed to, if any. Client-side, and
  // honestly so: it hides rows the server sent rather than asking for
  // different ones, and the badge says whose are showing.
  const [only, setOnly] = useState<number | null>(null);

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["competitors", days, order],
    queryFn: () => api.competitors(days, order),
  });

  // Confirming or dismissing a company changes who is watched, and four
  // other pages repeat that, all cached for a minute with no refetch on
  // focus.
  const invalidate = () =>
    Promise.all(
      [["competitors"], ["overview"], ["feed"], ["companies"], ["competitive-analysis"]].map(
        (queryKey) => queryClient.invalidateQueries({ queryKey })
      )
    );

  // Optimistic: the suggestion leaves the list the moment it is answered,
  // and comes back if the server refuses. A dismissal can be undone from
  // its toast; a confirmation cannot, because it has already re-matched the
  // reader's feed against the company.
  const decide = useMutation({
    mutationFn: ({ id, confirm }: { id: number; confirm: boolean }) =>
      api.decideCompetitor(id, confirm),
    onMutate: async ({ id }) => {
      await queryClient.cancelQueries({ queryKey: ["competitors"] });
      const before = queryClient.getQueriesData<Competitors>({ queryKey: ["competitors"] });
      queryClient.setQueriesData<Competitors>({ queryKey: ["competitors"] }, (data) =>
        data ? { ...data, suggested: data.suggested.filter((row) => row.id !== id) } : data
      );
      return { before };
    },
    onError: (_error, _vars, context) => {
      for (const [key, data] of context?.before ?? []) queryClient.setQueryData(key, data);
      toast({ title: "That did not save. Try again.", tone: "negative" });
    },
    onSuccess: (_result, { id, confirm }) => {
      toast(
        confirm
          ? { title: "Now watching", tone: "positive" }
          : {
              title: "Not a competitor",
              tone: "positive",
              action: {
                label: "Undo",
                onClick: () => {
                  void api.undoDismissCompetitor(id).then(invalidate, () =>
                    toast({ title: "That could not be undone.", tone: "negative" })
                  );
                },
              },
            }
      );
      return invalidate();
    },
  });

  const suggest = useMutation({
    mutationFn: api.suggestCompetitors,
    onSuccess: invalidate,
  });

  // TanStack Table v9: features are opted into explicitly, and only the
  // sorting feature is named here.
  const columns = useColumns();
  const table = useTable<typeof FEATURES, Competitor>({
    features: FEATURES,
    data: data?.confirmed ?? [],
    columns,
    state: { sorting },
    onSortingChange: setSorting,
  });

  if (isLoading) {
    return (
      <div className="space-y-5">
        <PageHeader title="Competitors" lede="What the companies you watch did, with the sentence it came from." />
        <SkeletonTable rows={4} cols={5} />
        <SkeletonCard lines={6} />
      </div>
    );
  }
  if (error || !data) {
    return (
      <EmptyState
        title="Competitors could not be loaded. Try again in a moment."
        action={<Button onClick={() => refetch()}>Try again</Button>}
      />
    );
  }

  const onlyName = data.confirmed.find((row) => row.id === only)?.name ?? null;
  const shown =
    only === null
      ? data.developments
      : data.developments.filter((development) => development.companyId === only);
  const withSite = data.confirmed.filter((row) => row.website);
  const withoutSite = data.confirmed.filter((row) => !row.website);

  return (
    <div className="space-y-5">
      <PageHeader
        title="Competitors"
        lede="What the companies you watch did, with the sentence it came from."
        action={
          data.discoveryAvailable && (
            <Button onClick={() => suggest.mutate()} loading={suggest.isPending}>
              Suggest some for me
            </Button>
          )
        }
      />

      <QuickAdd />

      {/* ------------------------------------------------------ suggestions */}
      {data.suggested.length > 0 && (
        <Card>
          <CardHeader
            title="Are these your competitors?"
            help={
              "Suggested from your industry and city. Nothing is watched until you say so. " +
              "Your size means a company you realistically win or lose work against; Market leader means one worth knowing about, whose pricing sets the ceiling, but not somebody you bid against. " +
              "Seen in our sources means an article we collected named them. Verified on their website means a web search found them and their own site, which we fetched, names them. " +
              "Unverified means the name came from the model's own knowledge and nothing of ours stands behind it. We have made no claim about any of them."
            }
          />
          <CardBody className="divide-y divide-border py-0">
            {data.suggested.map((company) => (
              <div
                key={company.id}
                className="flex flex-wrap items-start justify-between gap-3 py-3"
              >
                <div className="min-w-[16rem] flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-h3 font-semibold">{company.name}</span>
                    {company.competitorType !== "unknown" && (
                      <Badge>{label(company.competitorType)}</Badge>
                    )}
                    {company.scale === "peer" && <Badge>Your size</Badge>}
                    {company.scale === "major" && <Badge tone="attention">Market leader</Badge>}
                    {company.evidenceLevel === "observed" ? (
                      <Badge tone="positive">Seen in our sources</Badge>
                    ) : company.evidenceLevel === "verified" ? (
                      <Badge tone="positive">Verified on their website</Badge>
                    ) : (
                      <Badge tone="attention">Unverified</Badge>
                    )}
                    {company.confidence !== null && (
                      <span className="tabular text-small text-text-subtle">
                        {Math.round(company.confidence * 100)}% overlap
                      </span>
                    )}
                  </div>
                  {company.suggestionNote && (
                    <p className="mt-0.5 text-body text-text-muted">{company.suggestionNote}</p>
                  )}
                  {company.evidenceLevel === "observed" && company.evidenceArticleId ? (
                    <p className="mt-1 text-small text-text-subtle">
                      Named in{" "}
                      <Link
                        href={`/feed/${company.evidenceArticleId}`}
                        className="underline underline-offset-2 hover:text-text"
                      >
                        {company.evidenceSnippet ?? "an article we collected"}
                      </Link>
                    </p>
                  ) : company.evidenceLevel === "verified" && company.evidenceUrl ? (
                    <p className="mt-1 text-small text-text-subtle">
                      Found by a web search; their own site names them:{" "}
                      <a
                        href={company.evidenceUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="underline underline-offset-2 hover:text-text"
                      >
                        {company.evidenceSnippet ?? company.evidenceUrl}
                      </a>
                    </p>
                  ) : (
                    <p className="mt-1 text-small text-text-subtle">
                      Not verified: suggested from the model&rsquo;s general knowledge. We have
                      no article and no website of theirs. Check it before watching it.
                    </p>
                  )}
                </div>
                <div className="flex shrink-0 gap-2">
                  <Button
                    variant="primary"
                    size="sm"
                    onClick={() => decide.mutate({ id: company.id, confirm: true })}
                    disabled={decide.isPending}
                  >
                    Watch
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => decide.mutate({ id: company.id, confirm: false })}
                    disabled={decide.isPending}
                  >
                    Not a competitor
                  </Button>
                </div>
              </div>
            ))}
          </CardBody>
        </Card>
      )}

      {/* ------------------------------------------------------- comparison */}
      {data.confirmed.length === 0 ? (
        <EmptyState
          icon={Users}
          title="You are not watching anyone yet. Confirm a suggestion above, or add a competitor in your business profile."
          action={
            <Link
              href="/settings"
              className="text-body font-medium text-text underline-offset-2 hover:underline"
            >
              Business profile
            </Link>
          }
        />
      ) : (
        <Card>
          <CardHeader
            title="Side by side"
            help="Only what an article has actually said; nothing inferred. There is no revenue, market share or pricing column because we have no evidence for them. Click a row to narrow the timeline below to that company."
          />
          <div className="overflow-x-auto">
            <table className="w-full min-w-[40rem] text-body">
              <thead>
                {table.getHeaderGroups().map((headerGroup) => (
                  <tr key={headerGroup.id} className="border-b border-border">
                    {headerGroup.headers.map((header, index) => {
                      const sorted = header.column.getIsSorted();
                      return (
                        <th
                          key={header.id}
                          scope="col"
                          className={cn(
                            "bg-surface px-4 py-2 text-start text-overline font-semibold tracking-[0.06em] text-text-subtle uppercase",
                            index === 0 && "sticky start-0 z-10 border-e border-border"
                          )}
                        >
                          {header.column.getCanSort() ? (
                            <button
                              type="button"
                              onClick={header.column.getToggleSortingHandler()}
                              className="inline-flex min-h-8 items-center gap-1 hover:text-text"
                              aria-sort={
                                sorted === "asc" ? "ascending" : sorted === "desc" ? "descending" : undefined
                              }
                            >
                              {flexRender(header.column.columnDef.header, header.getContext())}
                              {sorted === "asc" && <ArrowUp className="h-3 w-3" aria-hidden="true" />}
                              {sorted === "desc" && <ArrowDown className="h-3 w-3" aria-hidden="true" />}
                            </button>
                          ) : (
                            flexRender(header.column.columnDef.header, header.getContext())
                          )}
                        </th>
                      );
                    })}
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
                        "cursor-pointer border-b border-border transition-colors duration-150 last:border-b-0",
                        selected ? "bg-sunken" : "hover:bg-sunken"
                      )}
                    >
                      {row.getAllCells().map((cell, index) => (
                        <td
                          key={cell.id}
                          className={cn(
                            "px-4 py-2.5 align-top",
                            index === 0 && "sticky start-0 z-10 border-e border-border bg-surface",
                            index === 0 && selected && "bg-sunken"
                          )}
                        >
                          {flexRender(cell.column.columnDef.cell, cell.getContext())}
                        </td>
                      ))}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {/* -------------------------------------------------------- in time */}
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
      <Card>
        <CardHeader
          title="What they've been doing"
          help="Each line is what an article said, with the sentence it came from. Rendered even when empty, so a reader who has just confirmed six competitors sees that we hold nothing yet rather than a page with a card missing."
          action={
            <div className="flex min-w-0 max-w-full flex-wrap items-center justify-end gap-2">
              <Segmented
                label="How far back"
                size="xs"
                options={(data.windowChoices?.length ? data.windowChoices : [90]).map((choice) => ({
                  value: choice,
                  label: WINDOW_LABELS[choice] ?? `${choice} days`,
                }))}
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
        <CardBody>
          {onlyName && (
            <p className="mb-3 flex flex-wrap items-center gap-2 text-small text-text-muted">
              <Badge tone="positive">{`${onlyName} only`}</Badge>
              <span>
                {shown.length} of {data.developments.length} in this period
              </span>
              <button
                type="button"
                onClick={() => setOnly(null)}
                className="min-h-8 underline-offset-2 hover:text-text hover:underline"
              >
                Show everyone
              </button>
            </p>
          )}
          {data.developments.length === 0 ? (
            <p className="text-body text-text-muted">
              {data.developmentsLimitation || "Nothing reported in this period."}
            </p>
          ) : shown.length === 0 ? (
            <p className="text-body text-text-muted">Nothing reported about {onlyName} in this period.</p>
          ) : (
            <ol className="relative ms-1.5 border-s border-border">
              {shown.map((development) => (
                <li key={development.id} className="rise relative ps-5 pb-5 last:pb-1">
                  <span
                    aria-hidden="true"
                    className={cn(
                      "absolute -start-[5px] top-2 h-[9px] w-[9px] rounded-full border-2",
                      development.verification === "assessed"
                        ? "border-chart-neutral bg-surface"
                        : "border-chart-neutral bg-chart-neutral"
                    )}
                  />
                  <p className="text-small text-text-subtle">
                    <time dateTime={development.occurredOn ?? undefined}>
                      {fullDate(development.occurredOn)}
                    </time>
                  </p>
                  <div className="mt-0.5 flex flex-wrap items-center gap-2">
                    {only === null && development.companyName && (
                      <span className="text-h3 font-semibold">{development.companyName}</span>
                    )}
                    <Badge>{label(development.kind)}</Badge>
                    {development.verification === "assessed" && (
                      <Badge tone="attention">Our reading, not a quote</Badge>
                    )}
                  </div>
                  <p className="mt-1 text-body">{development.headline}</p>
                  {development.evidence && (
                    <EvidenceQuote
                      className="mt-2"
                      quote={development.evidence}
                      sourceName={development.sourceName ?? "Source"}
                      sourceUrl={`/feed/${development.articleId}`}
                    />
                  )}
                  {!development.evidence && (
                    <p className="mt-1 text-small text-text-subtle">
                      <Link href={`/feed/${development.articleId}`} className="underline-offset-2 hover:underline">
                        {development.sourceName ?? "Source"}
                      </Link>
                    </p>
                  )}
                </li>
              ))}
            </ol>
          )}
        </CardBody>
      </Card>

      {/* ------------------------------------------------------------ social */}
      {withSite.length > 0 && (
        <div className="space-y-4">
          {withSite.map((row) => (
            <SocialPanel key={row.id} companyId={row.id} companyName={row.name} />
          ))}
        </div>
      )}
      {withoutSite.length > 0 && (
        <Card>
          <CardHeader
            title="Nothing to read yet"
            help="We read a competitor's own website for notices and accounts. Without one there is nothing to collect, and we do not guess. Give us the address and the weekly check confirms the page names them."
          />
          <CardBody className="py-1">
            <ul className="divide-y divide-border">
              {withoutSite.map((row) => (
                <WebsiteRow key={row.id} company={row} />
              ))}
            </ul>
          </CardBody>
        </Card>
      )}
    </div>
  );
}

/**
 * One company we cannot read yet, with the box that fixes it. The address
 * is checked for shape here and for truth by the weekly verification, so
 * a wrong one is caught rather than trusted.
 */
function WebsiteRow({ company }: { company: Competitor }) {
  const queryClient = useQueryClient();
  const toast = useToast();
  const [draft, setDraft] = useState("");
  const [problem, setProblem] = useState<string | null>(null);

  const save = useMutation({
    mutationFn: (website: string) => api.setCompetitorWebsite(company.id, website),
    onSuccess: (result) => {
      setProblem(null);
      toast({ title: "Website added", description: result.message, tone: "positive" });
      return Promise.all(
        [["competitors"], ["overview"]].map((queryKey) => queryClient.invalidateQueries({ queryKey }))
      );
    },
    onError: (error) => setProblem((error as Error).message || "That did not save."),
  });

  return (
    <li className="py-2">
      <form
        className="flex flex-wrap items-center gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          if (draft.trim()) save.mutate(draft.trim());
        }}
      >
        <span className="min-w-[10rem] text-body font-medium">{company.name}</span>
        <span className="text-small text-text-subtle">No website yet</span>
        <Input
          aria-label={`Website for ${company.name}`}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          placeholder="example.com"
          className="w-auto min-w-[14rem] flex-1"
          maxLength={300}
        />
        <Button type="submit" size="sm" disabled={!draft.trim()} loading={save.isPending}>
          Add website
        </Button>
      </form>
      {problem && (
        <p role="alert" className="mt-1 text-small text-negative-text">
          {problem}
        </p>
      )}
    </li>
  );
}

const FEATURES = { rowSortingFeature };
const helper = createColumnHelper<typeof FEATURES, Competitor>();

function useColumns() {
  return helper.columns([
    helper.accessor("name", {
      header: "Company",
      cell: (info) => (
        <span>
          <Link
            href={`/competitors/${info.row.original.id}`}
            className="font-medium underline-offset-2 hover:underline"
          >
            {info.getValue()}
          </Link>
          {(info.row.original.flags ?? []).length > 0 && (
            <span className="mt-0.5 flex items-center gap-1 text-small text-negative-text">
              {info.row.original.flags.join(" · ")}
              <Tooltip
                label="About this note"
                content="From the weekly check of their website: a site gone for three weeks, a domain that now goes elsewhere, a page that no longer says the name, or a company out of the news for half a year. Nothing is removed on the strength of it."
              />
            </span>
          )}
        </span>
      ),
    }),
    helper.accessor("relationship", {
      header: "Relationship",
      cell: (info) => <span className="text-text-muted">{label(info.getValue())}</span>,
    }),
    helper.accessor("scale", {
      header: "Rival",
      cell: (info) =>
        info.getValue() === "peer" ? (
          <Badge>Your size</Badge>
        ) : info.getValue() === "major" ? (
          <Badge tone="attention">Market leader</Badge>
        ) : (
          <span className="text-text-subtle">Not classified</span>
        ),
    }),
    helper.accessor("sector", {
      header: "Sector",
      cell: (info) => info.getValue() ?? <span className="text-text-subtle">Not recorded</span>,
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
            <span className="ms-1.5 text-small text-text-subtle">{fullDate(latest.occurredOn)}</span>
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

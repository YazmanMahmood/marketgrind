"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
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
import { cn } from "@/lib/cn";
import { fullDate, safeHttpUrl, label } from "@/lib/format";
import type { CompanyBrief, CompetitorRow, EvidenceItem } from "@/lib/types";

const WINDOW_LABELS: Record<number, string> = {
  30: "30 days",
  90: "3 months",
  180: "6 months",
  365: "1 year",
};

/**
 * Competitive Analysis.
 *
 * Three layers, each resting on the one below. The matrix: every watched
 * company with what we can count beside it -- mentions, reported
 * developments, their own announcements, website notices -- and the kinds
 * those fell into. The evidence: every one of those items, numbered. The
 * brief: what a model made of the numbered evidence, in which every move
 * cites numbers and an uncited move was demoted to a gap before it got
 * here. Click a number and the item it rests on is highlighted below.
 *
 * The brief is written on request and cached, because writing it spends
 * money; the matrix and the evidence are free and always shown.
 */
function CompetitiveAnalysisPage() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const queryClient = useQueryClient();
  const days = Number(params.get("days") ?? "90") || 90;
  const [focus, setFocus] = useState<number | null>(null);
  const [company, setCompany] = useState<number | null>(null);

  const { data, isLoading, error } = useQuery({
    queryKey: ["competitive-analysis", days],
    queryFn: () => api.competitiveAnalysis({ days }),
  });

  const write = useMutation({
    mutationFn: () => api.writeCompetitiveAnalysis(days),
    onSuccess: (fresh) => queryClient.setQueryData(["competitive-analysis", days], fresh),
  });

  if (isLoading) return <SkeletonCard lines={6} />;
  if (error || !data) {
    return <EmptyState title="Could not load the analysis." description={(error as Error | null)?.message} />;
  }

  const kinds = Array.from(new Set(data.rows.flatMap((row) => Object.keys(row.kinds)))).sort();
  const shownItems =
    company === null ? data.items : data.items.filter((i) => i.companyId === company);
  const companyName = data.rows.find((r) => r.companyId === company)?.name ?? "";

  return (
    <div className="space-y-5">
      <PageHeader
        title="Competitive analysis"
        lede="Your watchlist as a whole, with every piece of evidence numbered."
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

      {data.rows.length === 0 ? (
        <EmptyState
          title="Not watching anyone yet."
          description={data.limitation}
          action={
            <Link
              href="/competitors"
              className="text-body font-medium text-positive-text hover:underline"
            >
              Choose competitors →
            </Link>
          }
        />
      ) : (
        <>
          {/* ------------------------------------------------------ matrix */}
          <Card>
            <CardHeader
              title="Side by side"
              help="What we hold on each company in the period. Click a row to narrow the evidence below to it."
            />
            <CardBody className="overflow-x-auto p-0">
              <table className="w-full text-body">
                <thead>
                  <tr className="border-b border-border text-start text-min font-medium tracking-[0.07em] text-text-subtle uppercase">
                    <th className="px-4 py-2">Company</th>
                    <th className="px-3 py-2">Mentions</th>
                    <th className="px-3 py-2">Reported</th>
                    <th className="px-3 py-2">Announced</th>
                    <th className="px-3 py-2">Notices</th>
                    {kinds.map((kind) => (
                      <th key={kind} className="px-3 py-2">
                        {label(kind)}
                      </th>
                    ))}
                    <th className="px-3 py-2">Latest</th>
                  </tr>
                </thead>
                <tbody>
                  {data.rows.map((row) => (
                    <MatrixRow
                      key={row.companyId}
                      row={row}
                      kinds={kinds}
                      selected={company === row.companyId}
                      onClick={() =>
                        setCompany(company === row.companyId ? null : row.companyId)
                      }
                    />
                  ))}
                </tbody>
              </table>
              <p className="px-4 py-3 text-min text-text-subtle">
                Counts only. There is no revenue, share or ranking column, because nothing we
                hold supports one.
              </p>
            </CardBody>
          </Card>

          {/* ------------------------------------------------------- brief */}
          <Card>
            <CardHeader
              title="The brief"
              hint={
                data.written
                  ? "Every move cites evidence by number. Anything the model wrote without a source we hold was moved to the gaps."
                  : "Written on request from the numbered evidence below, and kept for a fortnight."
              }
              action={
                !data.written &&
                data.items.length > 0 && (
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
                <p className="text-body text-text-muted">{data.limitation}</p>
              )}
              {!data.modelAvailable && !data.written && data.items.length > 0 && (
                <p className="text-small text-text-subtle">
                  The brief needs Gemini, which is not configured on this deployment. The
                  matrix and the evidence do not.
                </p>
              )}
              {write.isError && (
                <p role="alert" className="text-body text-negative-text">
                  {(write.error as Error).message}
                </p>
              )}

              {data.written && (
                <>
                  {data.overall && <p className="text-body">{data.overall}</p>}
                  <div className="grid gap-4 lg:grid-cols-2">
                    {data.briefs.map((brief) => (
                      <BriefCard key={brief.name} brief={brief} onCite={setFocus} />
                    ))}
                  </div>
                  {data.gaps.length > 0 && (
                    <div className="border-t border-border pt-3">
                      <p className="mb-1 text-min tracking-wide text-text-subtle uppercase">
                        What this evidence cannot tell you
                      </p>
                      <ul className="list-disc space-y-0.5 ps-4 text-small text-text-muted">
                        {data.gaps.map((gap, index) => (
                          <li key={index}>{gap}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  <p className="text-min text-text-subtle">
                    Written by a model from the evidence below and nothing else. It is a
                    reading, not a finding; the numbers are how you check it.
                  </p>
                </>
              )}
            </CardBody>
          </Card>

          {/* ---------------------------------------------------- evidence */}
          <Card>
            <CardHeader
              title={`The evidence${company !== null ? `: ${companyName}` : ""}`}
              help="Every item the brief may cite, numbered. Reported means an article said it; announced means the company did, on its own channel."
              action={
                company !== null && (
                  <button
                    type="button"
                    onClick={() => setCompany(null)}
                    className="text-small text-text-subtle hover:text-text"
                  >
                    Show everyone
                  </button>
                )
              }
            />
            <CardBody className="p-0">
              {shownItems.length === 0 ? (
                <p className="px-4 py-6 text-center text-body text-text-muted">
                  {data.items.length === 0
                    ? "Nothing recorded in this period."
                    : "Nothing recorded for this company in this period."}
                </p>
              ) : (
                <ol className="divide-y divide-border">
                  {shownItems.map((item) => (
                    <EvidenceLine
                      key={item.index}
                      item={item}
                      focused={focus === item.index}
                      dimmed={focus !== null && focus !== item.index}
                    />
                  ))}
                </ol>
              )}
            </CardBody>
          </Card>
        </>
      )}
    </div>
  );
}

function MatrixRow({
  row,
  kinds,
  selected,
  onClick,
}: {
  row: CompetitorRow;
  kinds: string[];
  selected: boolean;
  onClick: () => void;
}) {
  return (
    <tr
      tabIndex={0}
      aria-selected={selected}
      onClick={onClick}
      onKeyDown={(keyEvent) => {
        if (keyEvent.key === "Enter" || keyEvent.key === " ") {
          keyEvent.preventDefault();
          onClick();
        }
      }}
      className={cn(
        "cursor-pointer border-b border-border transition-colors last:border-b-0",
        selected ? "bg-positive-soft" : "hover:bg-sunken"
      )}
    >
      <td className="px-4 py-2.5">
        <span className="font-medium">{row.name}</span>
        <span className="ms-2 text-min text-text-subtle">
          {label(row.relationship)}
          {row.scale === "major" ? " · market leader" : row.scale === "peer" ? " · your size" : ""}
        </span>
      </td>
      <Count value={row.mentions} />
      <Count value={row.developments} />
      <Count value={row.findings} />
      <Count value={row.notices} />
      {kinds.map((kind) => (
        <Count key={kind} value={row.kinds[kind] ?? 0} shade />
      ))}
      <td className="px-3 py-2.5 text-small text-text-subtle">
        {row.latest ? fullDate(row.latest) : <span className="text-text-subtle">Nothing yet</span>}
      </td>
    </tr>
  );
}

function Count({ value, shade }: { value: number; shade?: boolean }) {
  return (
    <td className="px-3 py-2.5">
      <span
        className={cn(
          "tabular inline-block min-w-[1.5rem] rounded-control px-1.5 py-0.5 text-center text-small",
          value === 0
            ? "text-text-subtle"
            : shade
              ? value >= 3
                ? "bg-negative-soft text-negative-text"
                : "bg-positive-soft text-positive-text"
              : "text-text"
        )}
      >
        {value}
      </span>
    </td>
  );
}

function BriefCard({
  brief,
  onCite,
}: {
  brief: CompanyBrief;
  onCite: (index: number) => void;
}) {
  return (
    <div className="rounded-control border border-border p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-body font-medium">{brief.name}</span>
        {brief.pressure && (
          <Badge
            tone={
              brief.pressure === "high"
                ? "negative"
                : brief.pressure === "medium"
                  ? "attention"
                  : "neutral"
            }
          >
            {brief.pressure} pressure
          </Badge>
        )}
      </div>
      {brief.summary && <p className="mt-1 text-body text-text-muted">{brief.summary}</p>}
      {brief.moves.length > 0 && (
        <ul className="mt-2 space-y-1.5">
          {brief.moves.map((move, index) => (
            <li key={index} className="text-body">
              {move.text}{" "}
              {move.refs.map((ref) => (
                <button
                  key={ref}
                  type="button"
                  onClick={() => onCite(ref)}
                  className="tabular ms-0.5 rounded-control border border-border px-1 text-min text-text-subtle hover:border-positive hover:text-text"
                  title="Show the evidence"
                >
                  {ref}
                </button>
              ))}
            </li>
          ))}
        </ul>
      )}
      {brief.why && <p className="mt-2 text-small text-text-subtle">{brief.why}</p>}
    </div>
  );
}

function EvidenceLine({
  item,
  focused,
  dimmed,
}: {
  item: EvidenceItem;
  focused: boolean;
  dimmed: boolean;
}) {
  // Only an http(s) address opens in a new tab and only a path of ours goes
  // through the router; anything else is shown without a link.
  const external = safeHttpUrl(item.url);
  const internal = item.url.startsWith("/") && !item.url.startsWith("//");
  return (
    <li
      id={`evidence-${item.index}`}
      className={cn(
        "px-4 py-3 transition-colors",
        focused ? "bg-positive-soft" : dimmed ? "opacity-60" : ""
      )}
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="tabular rounded-control border border-border px-1 text-min text-text-subtle">
          {item.index}
        </span>
        <span className="text-body font-medium">{item.company}</span>
        <Badge>{label(item.kind)}</Badge>
        <Badge tone={item.source === "article" ? "neutral" : "attention"}>
          {item.source === "article"
            ? "reported"
            : item.source === "post"
              ? "they announced"
              : "on their website"}
        </Badge>
        {item.verification === "assessed" && <Badge tone="attention">our reading</Badge>}
        <span className="ms-auto text-min text-text-subtle">{fullDate(item.occurredOn)}</span>
      </div>
      <p className="mt-1 text-body">{item.headline}</p>
      {item.evidence && item.evidence !== item.headline && (
        <blockquote className="mt-1 border-s-2 border-border ps-3 text-small text-text-muted italic">
          “{item.evidence}”
        </blockquote>
      )}
      <p className="mt-1 text-min text-text-subtle">
        {external ? (
          <a href={external} target="_blank" rel="noopener noreferrer" className="hover:underline">
            Open the source
          </a>
        ) : internal ? (
          <Link href={item.url} className="hover:underline">
            Open the article
          </Link>
        ) : (
          <span>Source address not usable</span>
        )}
      </p>
    </li>
  );
}

export default function Page() {
  return (
    <Suspense fallback={<SkeletonCard lines={6} />}>
      <CompetitiveAnalysisPage />
    </Suspense>
  );
}

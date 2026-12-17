"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";

import {
  Button,
  Card,
  CardBody,
  CardHeader,
  Chip,
  Empty,
  EstimateFootnote,
  Skeleton,
} from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { ago, isSaving, percent, range, safeHttpUrl, titleCase } from "@/lib/format";
import { usePageTitle } from "@/lib/page-title";

/**
 * One development in full.
 *
 * The order is the order a reader needs it in: what happened, the figures it
 * contains with the sentence each was read from, what it may cost them, and
 * why it reached them. The publisher's text never appears — the headline, the
 * source, the date, a link and our own summary are the whole of what we are
 * entitled to show.
 */
export default function EventPage() {
  const params = useParams<{ id: string }>();
  const id = Number(params.id);
  const queryClient = useQueryClient();

  const { data, isLoading, error } = useQuery({
    queryKey: ["event", id],
    queryFn: () => api.event(id),
    enabled: Number.isFinite(id),
  });

  // Saving is a fact about the event, and the feed and the overview both
  // repeat it. Both are cached for a minute and neither refetches on focus,
  // so a save that only refreshed this page would leave "Back to the feed"
  // landing on a card still offering to save what was just saved.
  const save = useMutation({
    mutationFn: () => api.toggleSave(id),
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: ["event", id] }),
        queryClient.invalidateQueries({ queryKey: ["feed"] }),
        queryClient.invalidateQueries({ queryKey: ["overview"] }),
      ]),
  });

  // The headline names the tab, once there is one. Before that, and when
  // there is nothing to show, the sidebar's name for this section does.
  usePageTitle(data?.title ?? null);

  if (isLoading) return <Skeleton className="h-96" />;
  if (error || !data) {
    return (
      <Empty
        title="We cannot show you that."
        hint="It may not exist, or it may not be one of yours."
        action={
          <Link href="/feed" className="text-body font-medium text-positive-text hover:underline">
            Back to the feed →
          </Link>
        }
      />
    );
  }

  const impact = data.impact;
  const priced = impact?.estimated && impact.pctLow !== null;
  const saving = priced && isSaving(impact!.pctLow, impact!.pctHigh);

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <Link
        href="/feed"
        className="inline-flex items-center gap-1.5 text-body text-text-subtle hover:text-text"
      >
        <ArrowLeft className="h-3.5 w-3.5" /> All intelligence
      </Link>

      <header>
        <div className="flex flex-wrap items-center gap-2 text-min text-text-subtle">
          {data.urgency === "high" && <Chip tone="cost">urgent</Chip>}
          {data.topic && <Chip>{titleCase(data.topic)}</Chip>}
          <span>{data.source?.name}</span>
          <span aria-hidden="true">·</span>
          <time dateTime={data.publishedAt ?? undefined}>{ago(data.publishedAt)}</time>
        </div>

        <h1 className="mt-2 text-h2 leading-tight font-semibold tracking-tight">
          {data.title}
        </h1>

        {data.summary && (
          <p className="mt-2 leading-relaxed text-text-muted">{data.summary}</p>
        )}

        <div className="mt-4 flex flex-wrap gap-2">
          <a
            href={safeHttpUrl(data.url)}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1.5 rounded-control border border-border bg-surface px-3 py-1.5 text-body hover:bg-sunken"
          >
            Read it at {data.source?.name ?? "the source"}
            <ExternalLink className="h-3.5 w-3.5" />
          </a>
          <Button onClick={() => save.mutate()} disabled={save.isPending}>
            {data.saved ? "Remove from saved" : "Save this"}
          </Button>
        </div>
      </header>

      {/* ------------------------------------------------------ the figures */}
      {data.facts.length > 0 && (
        <Card>
          <CardHeader
            title="What changed"
            help="Each figure with the sentence it was read from."
          />
          <CardBody className="divide-y divide-border">
            {data.facts.map((fact) => (
              <div key={fact.id} className="py-2.5 first:pt-0 last:pb-0">
                <div className="flex flex-wrap items-baseline gap-2">
                  <span className="text-body font-medium capitalize">
                    {(fact.commodity ?? "figure").replace(/_/g, " ")}
                  </span>
                  {fact.direction && (
                    <Chip tone={fact.direction === "up" ? "cost" : "saving"}>
                      {fact.direction}
                    </Chip>
                  )}
                  {fact.magnitude !== null && (
                    <span className="tabular text-body">
                      {fact.magnitude}{" "}
                      <span className="text-min text-text-subtle">
                        {(fact.unit ?? "").replace(/_/g, " ")}
                      </span>
                    </span>
                  )}
                  {fact.previousValue !== null && fact.newValue !== null && (
                    <span className="tabular text-min text-text-subtle">
                      {fact.previousValue} → {fact.newValue}
                    </span>
                  )}
                </div>
                {fact.evidence && (
                  <p className="mt-1 border-l-2 border-border pl-3 text-small italic text-text-muted">
                    “{fact.evidence}”
                  </p>
                )}
              </div>
            ))}
            <p className="pt-2.5 text-min text-text-subtle">
              Nothing here was calculated. Every number was found in the article, and
              anything our analysis reported that was not in the text was discarded
              before it reached you.
            </p>
          </CardBody>
        </Card>
      )}

      {/* ------------------------------------------------------- the impact */}
      {impact && (
        <Card>
          <CardHeader
            title="What this costs you"
            help="Worked out from the figures above and your own business profile."
          />
          <CardBody>
            {!impact.estimated ? (
              <>
                <p className="rounded-control bg-attention-soft px-3 py-2 text-body text-attention-text">
                  {impact.unestimableReason ?? "We cannot estimate what this costs you."}
                </p>
                {impact.unestimableReason?.includes("settings") && (
                  <Link
                    href="/settings"
                    className="mt-3 inline-block text-body font-medium text-positive-text hover:underline"
                  >
                    Fill that in now →
                  </Link>
                )}
              </>
            ) : (
              <>
                <p className="text-small text-text-subtle">
                  {saving ? "This may save you" : "This may add"}
                </p>
                <p
                  className={`tabular mt-0.5 text-kpi font-semibold ${
                    saving ? "text-positive-text" : "text-negative-text"
                  }`}
                >
                  {range(impact.pctLow, impact.pctHigh, percent)}
                  <span className="ml-1.5 text-body font-normal text-text-subtle">
                    of your monthly costs
                  </span>
                </p>

                <div className="mt-3 flex flex-wrap gap-1.5">
                  {impact.confidence && (
                    <Chip tone={impact.confidence === "low" ? "caution" : "neutral"}>
                      {impact.confidence} confidence
                    </Chip>
                  )}
                  {impact.timeHorizon && <Chip>{impact.timeHorizon}</Chip>}
                  {impact.effectChannel && <Chip>{impact.effectChannel}</Chip>}
                </div>

                {impact.explanation && (
                  <p className="mt-4 leading-relaxed">{impact.explanation}</p>
                )}

                {impact.assumptions.length > 0 && (
                  <div className="mt-4 rounded-control bg-bg px-3.5 py-3">
                    <p className="text-min font-medium uppercase tracking-[0.07em] text-text-subtle">
                      What we assumed
                    </p>
                    <ul className="mt-1.5 list-disc space-y-1 pl-4 text-small text-text-muted">
                      {impact.assumptions.map((line, index) => (
                        <li key={`${index}-${line}`}>{line}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {impact.actions.length > 0 && (
                  <div className="mt-4">
                    <p className="text-body font-medium">What you could do</p>
                    <ul className="mt-1.5 list-disc space-y-1.5 pl-4 text-body text-text-muted">
                      {impact.actions.map((line, index) => (
                        <li key={`${index}-${line}`}>{line}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </>
            )}
            <EstimateFootnote />
          </CardBody>
        </Card>
      )}

      {/* ------------------------------------------------- why it matters */}
      {data.implication && (
        <Card>
          <CardHeader
            title="Why it matters to you"
            hint={data.implication.label}
            help="Written for businesses of your industry, type and country, from the figures above. No figure here is the model's own."
          />
          <CardBody className="space-y-3">
            <p className="leading-relaxed">{data.implication.whyItMatters}</p>
            {data.implication.whatToWatch && (
              <p className="text-body text-text-muted">
                <span className="font-medium text-text">What to watch: </span>
                {data.implication.whatToWatch}
              </p>
            )}
            {data.implication.suggestedActions.length > 0 && (
              <div>
                <p className="text-body font-medium">What you could do</p>
                <ul className="mt-1.5 list-disc space-y-1.5 pl-4 text-body text-text-muted">
                  {data.implication.suggestedActions.map((line, index) => (
                    <li key={`${index}-${line}`}>{line}</li>
                  ))}
                </ul>
              </div>
            )}
            <p className="text-min text-text-subtle">
              <Chip tone={data.implication.confidence === "high" ? "neutral" : "caution"}>
                {data.implication.confidence} confidence
              </Chip>{" "}
              {data.implication.label}. Money figures, where there are any, come only from the
              estimate above.
            </p>
          </CardBody>
        </Card>
      )}

      <p className="text-small text-text-subtle">
        You are seeing this because {data.why}.
      </p>
    </div>
  );
}

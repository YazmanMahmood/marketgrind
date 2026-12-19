"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Bookmark, BookmarkCheck, ExternalLink } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";

import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  EstimateFootnote,
  EvidenceQuote,
  MoneyRange,
  SkeletonCard,
  Tooltip,
  useToast,
} from "@/components/ui/primitives";
import { GlossaryText } from "@/components/glossary-text";
import { api } from "@/lib/api";
import { ago, figure, fullDate, isSaving, label, percent, range, safeHttpUrl } from "@/lib/format";
import { usePageTitle } from "@/lib/page-title";

/**
 * One development in full.
 *
 * The order is the order a reader needs it in: what happened, the figures
 * it contains with the sentence each was read from, what it may cost them,
 * why it matters to a business like theirs, and why it reached them. The
 * publisher's text never appears beyond the quoted sentences: the
 * headline, the source, the date, a link and our own summary are the whole
 * of what we are entitled to show.
 */
export default function EventPage() {
  const params = useParams<{ id: string }>();
  const id = Number(params.id);
  const queryClient = useQueryClient();
  const toast = useToast();

  const { data, isLoading, error } = useQuery({
    queryKey: ["event", id],
    queryFn: () => api.event(id),
    enabled: Number.isFinite(id),
  });

  // Saving is a fact about the event, and the feed and Today both repeat
  // it. Both are cached for a minute and neither refetches on focus, so a
  // save that only refreshed this page would leave the feed still offering
  // to save what was just saved.
  const save = useMutation({
    mutationFn: () => api.toggleSave(id),
    onSuccess: () => {
      toast({ title: data?.saved ? "Removed from saved" : "Saved", tone: "positive" });
      return Promise.all([
        queryClient.invalidateQueries({ queryKey: ["event", id] }),
        queryClient.invalidateQueries({ queryKey: ["feed"] }),
        queryClient.invalidateQueries({ queryKey: ["overview"] }),
      ]);
    },
  });

  // The headline names the tab, once there is one. Before that, and when
  // there is nothing to show, the sidebar's name for this section does.
  usePageTitle(data?.title ?? null);

  if (isLoading) {
    return (
      <div className="mx-auto max-w-3xl space-y-5">
        <SkeletonCard lines={4} />
        <SkeletonCard lines={3} />
      </div>
    );
  }
  if (error || !data) {
    return (
      <EmptyState
        title="We cannot show you that. It may not exist, or it may not be one of yours."
        action={
          <Link
            href="/feed"
            className="text-body font-medium text-text underline-offset-2 hover:underline"
          >
            Back to the feed
          </Link>
        }
      />
    );
  }

  const impact = data.impact;
  const priced = Boolean(impact?.estimated && impact.pctLow !== null);
  const saving = priced && isSaving(impact!.pctLow, impact!.pctHigh);
  const url = safeHttpUrl(data.url);
  const needsProfile = Boolean(
    impact && !impact.estimated && impact.unestimableReason?.includes("settings")
  );

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <Link
        href="/feed"
        className="inline-flex min-h-10 items-center gap-1.5 text-body text-text-muted hover:text-text"
      >
        <ArrowLeft className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" /> Feed
      </Link>

      <header>
        <div className="flex flex-wrap items-center gap-2 text-small text-text-subtle">
          {data.urgency === "high" && <Badge tone="negative">Urgent</Badge>}
          {data.topic && <Badge>{label(data.topic)}</Badge>}
          {data.source?.name && <span>{data.source.name}</span>}
          <span aria-hidden="true">·</span>
          <time dateTime={data.publishedAt ?? undefined}>{ago(data.publishedAt)}</time>
        </div>

        <h1 className="mt-2 font-serif text-h1 font-semibold tracking-tight">{data.title}</h1>

        {data.summary && (
          <p className="mt-3 text-body leading-relaxed text-text-muted"><GlossaryText text={data.summary} /></p>
        )}

        <div className="mt-4 flex flex-wrap gap-2">
          {url && (
            <a
              href={url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex h-9 items-center gap-1.5 rounded-control border border-border bg-surface px-3 text-body font-medium text-text hover:bg-sunken pointer-coarse:h-10"
            >
              Read it at {data.source?.name ?? "the source"}
              <ExternalLink className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
            </a>
          )}
          <Button onClick={() => save.mutate()} loading={save.isPending}>
            {data.saved ? (
              <BookmarkCheck className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
            ) : (
              <Bookmark className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
            )}
            {data.saved ? "Saved" : "Save"}
          </Button>
        </div>
      </header>

      {/* ------------------------------------------------------ the figures */}
      {data.facts.length > 0 && (
        <Card>
          <CardHeader
            title="What changed"
            help="Each figure with the sentence it was read from. Nothing here was calculated: every number was found in the article, and anything our analysis reported that was not in the text was discarded before it reached you."
          />
          <CardBody className="divide-y divide-border">
            {data.facts.map((fact) => (
              <div key={fact.id} className="py-3 first:pt-1 last:pb-1">
                <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                  <span className="text-h3 font-semibold">{label(fact.commodity ?? "figure")}</span>
                  {fact.direction && (
                    <Badge tone={fact.direction === "up" ? "negative" : "positive"}>
                      {fact.direction}
                    </Badge>
                  )}
                  {fact.previousValue !== null && fact.newValue !== null ? (
                    <span className="tabular text-body">
                      <span className="text-text-subtle">{figure(fact.previousValue)}</span>
                      <span className="text-text-subtle"> to </span>
                      <strong>{figure(fact.newValue, fact.unit ? label(fact.unit) : null)}</strong>
                    </span>
                  ) : fact.magnitude !== null ? (
                    <span className="tabular text-body">
                      <strong>{figure(fact.magnitude, fact.unit ? label(fact.unit) : null)}</strong>
                    </span>
                  ) : null}
                </div>
                {fact.evidence && (
                  <EvidenceQuote
                    className="mt-2"
                    quote={fact.evidence}
                    sourceName={data.source?.name}
                    sourceUrl={data.url}
                    when={fact.effectiveDate ? fullDate(fact.effectiveDate) : null}
                  />
                )}
              </div>
            ))}
          </CardBody>
        </Card>
      )}

      {/* ------------------------------------------------------- the impact */}
      {impact && (
        <Card>
          <CardHeader
            title="What this costs you"
            help="Worked out from the figures above and your own business profile. Estimates are based on your profile and public figures, not financial advice."
          />
          <CardBody>
            {!impact.estimated ? (
              <p className="text-body text-attention-text">
                {impact.unestimableReason ?? "We cannot estimate what this costs you."}
                {needsProfile && (
                  <>
                    {" "}
                    <Link href="/settings#costs" className="font-medium underline underline-offset-2">
                      Fill that in now
                    </Link>
                  </>
                )}
              </p>
            ) : (
              <>
                <p className="text-small text-text-subtle">
                  {saving ? "This may save you" : "This may add"}
                </p>
                <p className="mt-0.5">
                  {impact.amountLow !== null && impact.amountHigh !== null ? (
                    <MoneyRange
                      className="text-kpi font-semibold"
                      low={impact.amountLow}
                      high={impact.amountHigh}
                      currency={impact.currency}
                      per="month"
                      tone={saving ? "positive" : "negative"}
                    />
                  ) : (
                    <span
                      className={`tabular text-kpi font-semibold ${
                        saving ? "text-positive-text" : "text-negative-text"
                      }`}
                    >
                      {range(impact.pctLow, impact.pctHigh, percent)}
                    </span>
                  )}
                </p>
                <p className="mt-1 text-small text-text-subtle">
                  {range(impact.pctLow, impact.pctHigh, percent)} of your monthly costs
                </p>

                <div className="mt-3 flex flex-wrap gap-1.5">
                  {impact.confidence && (
                    <Badge tone={impact.confidence === "low" ? "attention" : "neutral"}>
                      {`${impact.confidence} confidence`}
                    </Badge>
                  )}
                  {impact.timeHorizon && <Badge>{impact.timeHorizon}</Badge>}
                  {impact.effectChannel && <Badge>{label(impact.effectChannel)}</Badge>}
                </div>

                {impact.explanation && (
                  <p className="mt-4 text-body leading-relaxed">{impact.explanation}</p>
                )}

                {impact.assumptions.length > 0 && (
                  <div className="mt-4 rounded-control bg-sunken px-3.5 py-3">
                    <p className="flex items-center gap-1 text-overline font-semibold tracking-[0.06em] text-text-subtle uppercase">
                      What we assumed
                      <Tooltip content="An estimate without its assumptions is not honest. These are the figures from your profile and the public figures the arithmetic rested on." />
                    </p>
                    <ul className="mt-1.5 list-disc space-y-1 ps-4 text-small text-text-muted">
                      {impact.assumptions.map((line, index) => (
                        <li key={`${index}-${line}`}>{line}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {impact.actions.length > 0 && (
                  <div className="mt-4">
                    <p className="text-body font-medium">What you could do</p>
                    <ul className="mt-1.5 list-disc space-y-1.5 ps-4 text-body text-text-muted">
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
            help="Written for businesses of your industry, type and country, from the figures above. No figure here is the model's own; money figures, where there are any, come only from the estimate above."
          />
          <CardBody className="space-y-3">
            <p className="text-body leading-relaxed"><GlossaryText text={data.implication.whyItMatters} /></p>
            {data.implication.whatToWatch && (
              <p className="text-body text-text-muted">
                <span className="font-medium text-text">What to watch: </span>
                {data.implication.whatToWatch}
              </p>
            )}
            {data.implication.suggestedActions.length > 0 && (
              <div>
                <p className="text-body font-medium">What you could do</p>
                <ul className="mt-1.5 list-disc space-y-1.5 ps-4 text-body text-text-muted">
                  {data.implication.suggestedActions.map((line, index) => (
                    <li key={`${index}-${line}`}>{line}</li>
                  ))}
                </ul>
              </div>
            )}
            <Badge tone={data.implication.confidence === "high" ? "neutral" : "attention"}>
              {`${data.implication.confidence} confidence`}
            </Badge>
          </CardBody>
        </Card>
      )}

      <p className="text-small text-text-subtle">You are seeing this because {data.why}.</p>
    </div>
  );
}

"use client";

import { useMutation } from "@tanstack/react-query";
import { useState } from "react";

import {
  Button,
  Card,
  CardBody,
  CardHeader,
  Chip,
  Empty,
  Skeleton,
} from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { fullDate } from "@/lib/format";
import type { EvaluationSection, EvaluationSource } from "@/lib/types";

/**
 * Evaluate a venture against the evidence we hold.
 *
 * The brief asks for nine dimensions and, in the same breath, says not to
 * invent market sizes, financial projections or competitor information. We
 * hold no market sizes. So several of the nine come back as gaps nearly
 * every time, and the design question for this page is what a gap should
 * look like.
 *
 * **A gap is shown as a result, not as a shortfall.** It gets the same row,
 * the same weight and a plain sentence saying what closing it would take.
 * Hiding the unanswered dimensions would make the page look complete and
 * leave a founder believing we had considered a market size we never saw.
 *
 * **Every answered dimension shows what it was read from.** The backend
 * demotes an uncited claim to a gap before it gets here, so anything
 * rendered as a finding has at least one source — and the source is listed
 * under it, linked where it came from an article.
 *
 * **It is asked for, not computed on arrival.** The evaluation calls a model
 * and costs money, so the page opens with a question rather than a result.
 */

export default function EvaluatePage() {
  const [idea, setIdea] = useState("");

  const run = useMutation({
    mutationFn: (value: string) => api.evaluate({ idea: value }),
  });

  const result = run.data;

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-lg font-semibold tracking-tight">Evaluate an idea</h1>
        <p className="mt-0.5 text-xs text-ink-subtle">
          We answer what our sources support and say plainly what they do not.
          Nothing here is estimated.
        </p>
      </div>

      <Card>
        <CardBody>
          <form
            onSubmit={(event) => {
              event.preventDefault();
              if (idea.trim().length >= 10) run.mutate(idea.trim());
            }}
            className="space-y-3"
          >
            <textarea
              value={idea}
              onChange={(event) => setIdea(event.target.value)}
              rows={3}
              maxLength={600}
              placeholder="An online furniture marketplace for Lahore, selling to households rather than offices."
              className="w-full resize-y rounded-md border border-line bg-paper px-3 py-2 text-sm outline-none placeholder:text-ink-subtle focus:border-charcoal"
            />
            <div className="flex items-center justify-between gap-3">
              <p className="text-2xs text-ink-subtle">
                Evaluated against your trade and market. A sentence is enough.
              </p>
              <Button
                type="submit"
                disabled={idea.trim().length < 10 || run.isPending}
              >
                {run.isPending ? "Reading the evidence…" : "Evaluate"}
              </Button>
            </div>
          </form>
        </CardBody>
      </Card>

      {run.isPending && <Skeleton className="h-64" />}

      {run.isError && (
        <Empty
          title="The evaluation could not be run"
          hint={(run.error as Error).message}
        />
      )}

      {result && (
        <>
          <Card>
            <CardHeader
              title={`${result.industryLabel} · ${result.countryName}`}
              hint={`${result.answeredCount} of ${result.sections.length} dimensions could be answered from ${result.sources.length} source${
                result.sources.length === 1 ? "" : "s"
              }.`}
            />
            <CardBody className="space-y-2">
              {result.limitation ? (
                <p className="text-sm text-ink-muted">{result.limitation}</p>
              ) : (
                result.summary && (
                  <p className="text-sm text-ink-muted">{result.summary}</p>
                )
              )}
            </CardBody>
          </Card>

          <Card>
            <CardBody className="p-0">
              <ul className="divide-y divide-line">
                {result.sections.map((section) => (
                  <li key={section.dimension} className="px-4 py-3">
                    <SectionRow section={section} />
                  </li>
                ))}
              </ul>
            </CardBody>
          </Card>
        </>
      )}
    </div>
  );
}

function SectionRow({ section }: { section: EvaluationSection }) {
  return (
    <div>
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-sm font-medium">{section.label}</p>
        {!section.answered && <Chip tone="neutral">not in our sources</Chip>}
      </div>

      <p
        className={cn(
          "mt-1 text-sm",
          section.answered ? "text-ink-muted" : "text-ink-subtle"
        )}
      >
        {section.answered ? section.finding : section.gap}
      </p>

      {section.used.length > 0 && (
        <ul className="mt-1.5 space-y-0.5">
          {section.used.map((source) => (
            <li key={source.index} className="text-2xs text-ink-subtle">
              <SourceLink source={source} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/**
 * One cited source.
 *
 * A competitor row is this business's own watchlist entry rather than
 * something published, so it has no article and no link. Rendering it as one
 * would promise a page that does not exist.
 */
function SourceLink({ source }: { source: EvaluationSource }) {
  const label = source.title ?? source.text;

  if (!source.url) {
    return (
      <span>
        [{source.index}] {label}
      </span>
    );
  }

  return (
    <span>
      [{source.index}]{" "}
      <a
        href={source.url}
        target="_blank"
        rel="noopener noreferrer"
        className="hover:underline"
      >
        {label}
      </a>
      {source.publishedAt && <> · {fullDate(source.publishedAt)}</>}
    </span>
  );
}

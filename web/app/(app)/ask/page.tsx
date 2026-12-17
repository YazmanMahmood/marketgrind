"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import {
  Button,
  Card,
  CardBody,
  CardHeader,
  PageHeader,
  Skeleton,
} from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { shortDate } from "@/lib/format";

/**
 * Ask AI.
 *
 * Every answer comes from this business's own rows, retrieved before the
 * question is asked, and the sources are listed beneath it. The footnote and
 * the source list are not decoration: an assistant that cannot show its
 * working is a confident voice with nothing behind it, and this is the
 * easiest surface in the product on which to sound authoritative about
 * nothing.
 */
export default function AskPage() {
  const [question, setQuestion] = useState("");

  const { data: suggestions } = useQuery({
    queryKey: ["ask-suggestions"],
    queryFn: api.askSuggestions,
  });

  const ask = useMutation({ mutationFn: (q: string) => api.ask(q) });
  const answer = ask.data;

  function submit(value: string) {
    const trimmed = value.trim();
    if (trimmed.length < 4) return;
    setQuestion(trimmed);
    ask.mutate(trimmed);
  }

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <PageHeader
        title="Ask"
        lede="Answered from your own feed, prices and companies, never from general knowledge."
      />

      <Card>
        <CardBody>
          <form
            onSubmit={(formEvent) => {
              formEvent.preventDefault();
              submit(question);
            }}
            className="space-y-3"
          >
            <textarea
              value={question}
              onChange={(textEvent) => setQuestion(textEvent.target.value)}
              aria-label="Your question"
              rows={2}
              maxLength={500}
              placeholder="How are fuel prices affecting my business?"
              className="w-full rounded-control border border-border bg-surface px-3 py-2 text-body outline-none placeholder:text-text-subtle"
            />
            <Button variant="primary" type="submit" disabled={ask.isPending}>
              {ask.isPending ? "Thinking…" : "Ask"}
            </Button>
          </form>
        </CardBody>
      </Card>

      {ask.isPending && <Skeleton className="h-32" />}

      {answer && !answer.ok && (
        <Card>
          <CardBody>
            <p className="rounded-control bg-attention-soft px-3 py-2 text-body text-attention-text">
              {answer.error}
            </p>
          </CardBody>
        </Card>
      )}

      {answer?.ok && (
        <Card>
          <CardHeader title="Answer" />
          <CardBody>
            {!answer.confident && (
              <p className="mb-3 rounded-control bg-attention-soft px-3 py-2 text-small text-attention-text">
                Answered from thin material — treat it as a steer rather than a
                finding.
              </p>
            )}
            <p className="leading-relaxed">{answer.answer}</p>

            {answer.sources.length > 0 ? (
              <div className="mt-4">
                <p className="text-min font-medium uppercase tracking-[0.07em] text-text-subtle">
                  What this used
                </p>
                <ol className="mt-1.5 list-decimal space-y-1 pl-5 text-body">
                  {answer.sources.map((source) => (
                    <li key={source.articleId}>
                      <Link
                        href={`/feed/${source.articleId}`}
                        className="hover:underline"
                      >
                        {source.title}
                      </Link>
                      <span className="ml-1.5 text-min text-text-subtle">
                        {source.sourceName} · {shortDate(source.publishedAt)}
                      </span>
                    </li>
                  ))}
                </ol>
              </div>
            ) : (
              <p className="mt-3 text-min text-text-subtle">
                No specific item was cited for this answer.
              </p>
            )}

            <p className="mt-4 border-t border-border pt-2.5 text-min text-text-subtle">
              Answered only from your own data. Any figure quoted was calculated by
              MarketGrind, not by the model. Not financial advice.
            </p>
          </CardBody>
        </Card>
      )}

      {suggestions && suggestions.length > 0 && (
        <Card>
          <CardHeader title="Things you could ask" />
          <CardBody className="flex flex-col items-start gap-1.5">
            {suggestions.map((suggestion) => (
              <button
                key={suggestion}
                type="button"
                onClick={() => submit(suggestion)}
                className="rounded-control px-2 py-1 text-left text-body text-text-muted hover:bg-sunken hover:text-text"
              >
                {suggestion}
              </button>
            ))}
          </CardBody>
        </Card>
      )}
    </div>
  );
}

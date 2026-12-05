"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { Button, Card, CardBody, CardHeader, Skeleton } from "@/components/ui/primitives";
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
      <header>
        <h1 className="text-xl font-semibold tracking-tight">Ask about your business</h1>
        <p className="mt-1 text-sm text-ink-muted">
          Answered from your own intelligence, cost estimates and the companies you
          watch — not from general knowledge. If we have nothing on something, the
          answer says so.
        </p>
      </header>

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
              rows={2}
              maxLength={500}
              placeholder="How are fuel prices affecting my business?"
              className="w-full rounded-md border border-line bg-paper px-3 py-2 text-sm outline-none placeholder:text-ink-subtle"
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
            <p className="rounded-md bg-gold-soft px-3 py-2 text-sm text-gold-ink">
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
              <p className="mb-3 rounded-md bg-gold-soft px-3 py-2 text-xs text-gold-ink">
                Answered from thin material — treat it as a steer rather than a
                finding.
              </p>
            )}
            <p className="leading-relaxed">{answer.answer}</p>

            {answer.sources.length > 0 ? (
              <div className="mt-4">
                <p className="text-2xs font-medium uppercase tracking-[0.07em] text-ink-subtle">
                  What this used
                </p>
                <ol className="mt-1.5 list-decimal space-y-1 pl-5 text-sm">
                  {answer.sources.map((source) => (
                    <li key={source.articleId}>
                      <Link
                        href={`/feed/${source.articleId}`}
                        className="hover:underline"
                      >
                        {source.title}
                      </Link>
                      <span className="ml-1.5 text-2xs text-ink-subtle">
                        {source.sourceName} · {shortDate(source.publishedAt)}
                      </span>
                    </li>
                  ))}
                </ol>
              </div>
            ) : (
              <p className="mt-3 text-2xs text-ink-subtle">
                No specific item was cited for this answer.
              </p>
            )}

            <p className="mt-4 border-t border-line pt-2.5 text-2xs text-ink-subtle">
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
                className="rounded-md px-2 py-1 text-left text-sm text-ink-muted hover:bg-ivory hover:text-ink"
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

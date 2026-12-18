"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import {
  Button,
  Card,
  CardBody,
  CardHeader,
  Field,
  PageHeader,
  SkeletonCard,
  Textarea,
  Tooltip,
} from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { shortDate } from "@/lib/format";

/**
 * Ask.
 *
 * Every answer comes from this business's own rows, retrieved before the
 * question is asked, and the sources are listed beneath it. The source list
 * is not decoration: an assistant that cannot show its working is a
 * confident voice with nothing behind it, and this is the easiest surface
 * in the product on which to sound authoritative about nothing.
 */
export default function AskPage() {
  return (
    <Suspense fallback={null}>
      <Ask />
    </Suspense>
  );
}

/**
 * The page itself. A question typed into the command palette arrives as
 * `?q=` and waits in the box, not asked: asking spends a model call, and
 * the reader should press the button that says so.
 */
function Ask() {
  const params = useSearchParams();
  const [question, setQuestion] = useState(() => params.get("q") ?? "");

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
        <CardBody className="py-4">
          <form
            onSubmit={(formEvent) => {
              formEvent.preventDefault();
              submit(question);
            }}
            className="space-y-3"
          >
            <Field label="Your question">
              <Textarea
                value={question}
                onChange={(textEvent) => setQuestion(textEvent.target.value)}
                rows={2}
                maxLength={500}
                placeholder="How are fuel prices affecting my business?"
              />
            </Field>
            <Button variant="primary" type="submit" loading={ask.isPending}>
              Ask
            </Button>
          </form>
        </CardBody>
      </Card>

      {ask.isPending && <SkeletonCard lines={4} />}

      {answer && !answer.ok && (
        <Card>
          <CardBody>
            <p className="text-body text-attention-text">{answer.error}</p>
          </CardBody>
        </Card>
      )}

      {answer?.ok && (
        <Card>
          <CardHeader
            title="Answer"
            help="Answered only from your own data. Any figure quoted was calculated by MarketGrind, not by the model. Not financial advice."
          />
          <CardBody className="py-4">
            {!answer.confident && (
              <p className="mb-3 text-small text-attention-text">
                Answered from thin material. Treat it as a steer rather than a finding.
              </p>
            )}
            <p className="text-body leading-relaxed">{answer.answer}</p>

            {answer.sources.length > 0 ? (
              <div className="mt-4">
                <p className="flex items-center gap-1 text-overline font-semibold tracking-[0.06em] text-text-subtle uppercase">
                  What this used
                  <Tooltip content="The items from your own feed that were read before the question was answered. Nothing outside them went in." />
                </p>
                <ol className="mt-1.5 list-decimal space-y-1 ps-5 text-body">
                  {answer.sources.map((source) => (
                    <li key={source.articleId}>
                      <Link
                        href={`/feed/${source.articleId}`}
                        className="underline-offset-2 hover:underline"
                      >
                        {source.title}
                      </Link>
                      <span className="ms-1.5 text-small text-text-subtle">
                        {source.sourceName} · {shortDate(source.publishedAt)}
                      </span>
                    </li>
                  ))}
                </ol>
              </div>
            ) : (
              <p className="mt-3 text-small text-text-subtle">
                No specific item was cited for this answer.
              </p>
            )}
          </CardBody>
        </Card>
      )}

      {suggestions && suggestions.length > 0 && (
        <Card>
          <CardHeader title="Things you could ask" />
          <CardBody className="flex flex-col items-start gap-0.5 py-2">
            {suggestions.map((suggestion) => (
              <Button
                key={suggestion}
                variant="ghost"
                size="sm"
                className="h-auto min-h-9 justify-start whitespace-normal py-1.5 text-start"
                onClick={() => submit(suggestion)}
              >
                {suggestion}
              </Button>
            ))}
          </CardBody>
        </Card>
      )}
    </div>
  );
}

"use client";

import Link from "next/link";
import { useEffect } from "react";

/**
 * Something threw while rendering a public page.
 *
 * The boundary for the signed-in pages is `(app)/error.tsx`, which keeps
 * the sidebar; this one has no shell to keep and draws its own frame. The
 * message shown is a sentence, not the error: the error text is for the
 * console and the log, and a stack trace on a page is a map handed to
 * whoever is looking for a way in.
 */
export default function Error({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <main id="main" className="grid min-h-screen place-items-center bg-ivory px-6 text-ink">
      <div role="alert" className="max-w-md text-center">
        <p className="text-2xs font-medium tracking-[0.12em] text-ink-muted uppercase">
          Something went wrong
        </p>
        <h1 className="mt-2 font-serif text-2xl leading-tight tracking-tight">
          This page could not be shown.
        </h1>
        <p className="mt-3 text-sm text-ink-muted">
          The fault is on our side, not yours. Trying again usually works; if it does not, the
          page will be back shortly.
        </p>
        {error.digest && (
          <p className="mt-2 text-2xs text-ink-muted">Reference {error.digest}</p>
        )}
        <div className="mt-6 flex flex-wrap justify-center gap-3">
          <button
            type="button"
            onClick={reset}
            className="rounded-md bg-charcoal px-3 py-1.5 text-sm font-medium text-ivory hover:bg-charcoal/90"
          >
            Try again
          </button>
          <Link
            href="/"
            className="rounded-md border border-line bg-paper px-3 py-1.5 text-sm hover:bg-ivory"
          >
            Back to the start
          </Link>
        </div>
      </div>
    </main>
  );
}

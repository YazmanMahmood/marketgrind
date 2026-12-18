"use client";

import { useEffect } from "react";

import { Button, EmptyState } from "@/components/ui/primitives";

/**
 * A signed-in page threw while rendering.
 *
 * The boundary sits inside the `(app)` layout, so the sidebar and the
 * reader's identity stay on screen and only the page's own area is
 * replaced. Every page already handles a failed request with its own
 * empty state; this catches the error a page did not expect — a figure
 * in a shape the formatter refused, a null where the type said there
 * could not be one — and keeps it from taking the whole application down.
 */
export default function AppError({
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
    <div role="alert">
      <EmptyState
        title="This page could not be shown."
        description={
          error.digest
            ? `The fault is on our side, not yours. Reference ${error.digest}.`
            : "The fault is on our side, not yours."
        }
        action={
          <Button variant="primary" onClick={reset}>
            Try again
          </Button>
        }
      />
    </div>
  );
}

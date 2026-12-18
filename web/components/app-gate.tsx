"use client";

import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { Shell } from "@/components/shell";
import { ApiError, api, setCsrfToken } from "@/lib/api";
import { setViewerCountry } from "@/lib/markets";

/**
 * Everything behind a sign-in.
 *
 * `/api/v1/me` is the gate. A 401 means not signed in, and the correct
 * response is to send the browser to the sign-in page with `next` set, so
 * that signing in returns them to the page they actually asked for.
 *
 * `/login` is a Next route now, so this is a router push: no round trip to
 * the server, and the shell below stays mounted while the sign-in page
 * renders. It was a hard navigation while the page was still Jinja.
 *
 * This used to be the `(app)` layout itself. It moved into a component so
 * the layout could be a server file and carry the one piece of metadata
 * every private page needs — the instruction to search engines not to
 * index it — which a client component cannot export.
 */
export function AppGate({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const { data, isLoading, error } = useQuery({
    queryKey: ["me"],
    queryFn: api.me,
  });

  useEffect(() => {
    if (data?.csrfToken) setCsrfToken(data.csrfToken);
  }, [data?.csrfToken]);

  // The reader is here. Once per load of the app, after `me` answers; the
  // server keeps the "new since your last visit" line steady within a visit.
  useEffect(() => {
    if (data?.id) void api.recordVisit().catch(() => undefined);
  }, [data?.id]);

  // Whose conventions money and dates are written in. Set before the first
  // private page renders, so no figure is painted in the wrong separators.
  setViewerCountry(data?.business?.country ?? null);

  useEffect(() => {
    if (error instanceof ApiError && error.isUnauthorised) {
      // Path and query together. A filtered feed or a shared link to one
      // development is the page they asked for, and sending them back to
      // the bare path after signing in would quietly drop the filters.
      const next = encodeURIComponent(window.location.pathname + window.location.search);
      router.replace(`/login?next=${next}`);
    }
  }, [error, router]);

  if (isLoading || (error instanceof ApiError && error.isUnauthorised)) {
    return (
      <div
        role="status"
        aria-live="polite"
        className="grid min-h-screen place-items-center text-body text-text-subtle"
      >
        Loading…
      </div>
    );
  }

  if (error) {
    return (
      <main id="main" className="grid min-h-screen place-items-center px-6 text-center">
        <div role="alert">
          <p className="text-body font-medium">The backend is not answering.</p>
          <p className="mt-1 text-small text-text-subtle">{(error as Error).message}</p>
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="mt-4 rounded-control border border-border bg-surface px-3 py-1.5 text-body hover:bg-sunken"
          >
            Try again
          </button>
        </div>
      </main>
    );
  }

  return <Shell me={data ?? null}>{children}</Shell>;
}

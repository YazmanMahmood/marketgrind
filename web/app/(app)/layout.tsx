"use client";

import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";

import { Shell } from "@/components/shell";
import { ApiError, api, setCsrfToken } from "@/lib/api";

/**
 * Everything behind a sign-in.
 *
 * `/api/v1/me` is the gate. A 401 means not signed in, and the correct
 * response is to send the browser to the existing Jinja login page — which
 * still works, still sets the same cookie, and did not need rebuilding for
 * this migration. `next` brings them back here afterwards.
 *
 * A hard navigation rather than a router push, because the login page is
 * served by the Python application rather than by Next.
 */
export default function AppLayout({ children }: { children: React.ReactNode }) {
  const { data, isLoading, error } = useQuery({
    queryKey: ["me"],
    queryFn: api.me,
  });

  useEffect(() => {
    if (data?.csrfToken) setCsrfToken(data.csrfToken);
  }, [data?.csrfToken]);

  useEffect(() => {
    if (error instanceof ApiError && error.isUnauthorised) {
      const next = encodeURIComponent(window.location.pathname);
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- /login is served by FastAPI/Jinja, not Next. router.push() would ask the Next router for a route that does not exist.
      window.location.href = `/login?next=${next}`;
    }
  }, [error]);

  if (isLoading || (error instanceof ApiError && error.isUnauthorised)) {
    return (
      <div className="grid min-h-screen place-items-center text-sm text-ink-subtle">
        Loading…
      </div>
    );
  }

  if (error) {
    return (
      <div className="grid min-h-screen place-items-center px-6 text-center">
        <div>
          <p className="text-sm font-medium">The backend is not answering.</p>
          <p className="mt-1 text-xs text-ink-subtle">
            {(error as Error).message}
          </p>
        </div>
      </div>
    );
  }

  return <Shell me={data ?? null}>{children}</Shell>;
}

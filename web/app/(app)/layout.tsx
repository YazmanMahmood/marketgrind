"use client";

import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { Shell } from "@/components/shell";
import { ApiError, api, setCsrfToken } from "@/lib/api";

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
 */
export default function AppLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const { data, isLoading, error } = useQuery({
    queryKey: ["me"],
    queryFn: api.me,
  });

  useEffect(() => {
    if (data?.csrfToken) setCsrfToken(data.csrfToken);
  }, [data?.csrfToken]);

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

"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";

import { ToastProvider } from "@/components/ui/toast";
import { TooltipProvider } from "@/components/ui/tooltip";

/**
 * Server state lives in TanStack Query.
 *
 * The defaults matter more than the choice of library. `staleTime` is a
 * minute because this is a product somebody opens, reads, and leaves open:
 * refetching the overview on every window focus would put real load on the
 * Python process to show a reader a page that has not changed.
 *
 * Retries are off for 4xx. A 401 means signed out and a 403 means a stale
 * token; retrying either three times just delays the correct response.
 */
export function Providers({ children }: { children: React.ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 60_000,
            refetchOnWindowFocus: false,
            retry: (failureCount, error) => {
              const status = (error as { status?: number })?.status ?? 0;
              if (status >= 400 && status < 500) return false;
              return failureCount < 2;
            },
          },
        },
      })
  );

  return (
    <QueryClientProvider client={client}>
      <TooltipProvider delayDuration={150} skipDelayDuration={400}>
        <ToastProvider>{children}</ToastProvider>
      </TooltipProvider>
    </QueryClientProvider>
  );
}

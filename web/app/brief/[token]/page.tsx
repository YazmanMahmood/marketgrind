"use client";

import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState } from "react";

import { WeeklyBriefSheet } from "@/components/weekly-brief";
import { EmptyState, SkeletonCard } from "@/components/ui/primitives";
import { api } from "@/lib/api";

/**
 * A shared weekly brief, readable without an account for seven days from
 * when it was shared. After that the server answers 410 and this says so.
 * Never indexed: the route is in PRIVATE_PREFIXES and the layout says
 * noindex.
 */
function Shared() {
  const params = useParams<{ token: string }>();
  const brief = useQuery({
    queryKey: ["shared-brief", params.token],
    queryFn: () => api.sharedBrief(params.token),
    retry: false,
  });
  if (brief.isLoading) return <SkeletonCard />;
  if (brief.error || !brief.data) {
    return <EmptyState title="This link has expired. Ask whoever shared it for a new one." />;
  }
  return <WeeklyBriefSheet brief={brief.data} linkItems={false} />;
}

export default function SharedBriefPage() {
  const [client] = useState(() => new QueryClient());
  return (
    <QueryClientProvider client={client}>
      <main className="mx-auto max-w-3xl px-4 py-8">
        <Shared />
      </main>
    </QueryClientProvider>
  );
}

"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { WeeklyBriefSheet } from "@/components/weekly-brief";
import { Button, PageHeader, SkeletonCard, useToast } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { fullDate } from "@/lib/format";

/**
 * The weekly brief, in the app. The same page is emailed on Monday at the
 * digest hour; here it can be printed or saved as a PDF by the browser, and
 * shared by a link that stops working after seven days.
 */
export default function WeeklyBriefPage() {
  const toast = useToast();
  const brief = useQuery({ queryKey: ["weekly-brief"], queryFn: api.weeklyBrief });
  const [link, setLink] = useState<{ url: string; expiresAt: string } | null>(null);
  const client = useQueryClient();
  const share = useMutation({
    mutationFn: api.shareWeeklyBrief,
    onSuccess: async (made) => {
      const url = `${window.location.origin}${made.path}`;
      setLink({ url, expiresAt: made.expiresAt });
      void client.invalidateQueries({ queryKey: ["weekly-brief"] });
      try {
        await navigator.clipboard.writeText(url);
        toast({ title: "Link copied", description: `It works until ${fullDate(made.expiresAt)}.`, tone: "positive" });
      } catch {
        toast({ title: "Link ready", description: "Copy it from the box below.", tone: "positive" });
      }
    },
  });

  // Withdraws every link made so far, including ones already sent on.
  const stop = useMutation({
    mutationFn: api.stopSharingWeeklyBrief,
    onSuccess: () => {
      setLink(null);
      toast({ title: "Sharing stopped", description: "Every link to this brief has stopped working.", tone: "positive" });
      return client.invalidateQueries({ queryKey: ["weekly-brief"] });
    },
    onError: () => toast({ title: "That did not work. Try again.", tone: "negative" }),
  });

  return (
    <div className="space-y-5">
      <div className="print:hidden">
        <PageHeader
          title="Weekly brief"
          lede="One page for the week: what reached you, what it may cost, and what is next. Emailed on Mondays at your digest hour."
          action={
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => window.print()}>Print or save as PDF</Button>
              <Button variant="primary" onClick={() => share.mutate()} loading={share.isPending}>
                Share a link
              </Button>
              {(link || brief.data?.linkLiveUntil) && (
                <Button variant="destructive" onClick={() => stop.mutate()} loading={stop.isPending}>
                  Stop sharing
                </Button>
              )}
            </div>
          }
        />
        {!link && brief.data?.linkLiveUntil && (
          <p className="mt-2 text-small text-text-muted">
            A link to this brief may still be open until {fullDate(brief.data.linkLiveUntil)}.
          </p>
        )}
        {link && (
          <p className="mt-2 text-small text-text-muted">
            Anyone with this link can read this brief until {fullDate(link.expiresAt)}:{" "}
            <input
              readOnly
              aria-label="Share link"
              value={link.url}
              onFocus={(event) => event.target.select()}
              className="mt-1 w-full rounded-control border border-border-control bg-sunken px-2 py-1 text-small"
            />
          </p>
        )}
      </div>
      {brief.isLoading || !brief.data ? <SkeletonCard /> : <WeeklyBriefSheet brief={brief.data} />}
    </div>
  );
}

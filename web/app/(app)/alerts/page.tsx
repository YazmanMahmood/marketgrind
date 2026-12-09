"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import {
  Card,
  CardBody,
  CardHeader,
  Chip,
  Empty,
  PageHeader,
  Skeleton,
} from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { ago, fullDate, titleCase } from "@/lib/format";
import type { Alert } from "@/lib/types";

/**
 * Alerts.
 *
 * What the product has actually sent this reader: each email, when it
 * went, whether it arrived, and what was in it. A record rather than a
 * feed -- the feed is on its own page -- so a reader who did not get a
 * digest can see whether one was sent, and a reader who got too many can
 * see which setting is making the noise and go and change it.
 */
export default function AlertsPage() {
  const { data, isLoading, error } = useQuery({
    queryKey: ["alerts"],
    queryFn: () => api.alerts({ limit: 50 }),
  });

  if (isLoading) return <Skeleton className="h-96" />;
  if (error || !data) {
    return <Empty title="Could not load your alerts." hint={(error as Error | null)?.message} />;
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Alerts"
        lede="Every email we have sent you, newest first: what was in it and whether it arrived."
        action={
          <Link href="/settings" className="text-xs text-ink-subtle hover:text-ink">
            Change what you get →
          </Link>
        }
      />

      <Card>
        <CardBody className="flex flex-wrap items-center gap-3 text-sm">
          {data.emailEnabled ? (
            <>
              <Chip tone="saving">email on</Chip>
              <span className="text-ink-muted">
                Urgent items go at once; the digest goes
                {data.digestHour !== null
                  ? ` daily at ${String(data.digestHour).padStart(2, "0")}:00`
                  : " daily"}
                .
              </span>
            </>
          ) : (
            <>
              <Chip>email off</Chip>
              <span className="text-ink-muted">
                Nothing is being sent. Turn email on in settings to get alerts.
              </span>
            </>
          )}
        </CardBody>
      </Card>

      {data.items.length === 0 ? (
        <Empty
          title="Nothing sent yet."
          hint="An alert appears here once one has gone out: an urgent item at once, or the daily digest at your chosen hour. Nothing has been sent to this account so far."
        />
      ) : (
        <Card>
          <CardHeader title={`${data.total} sent`} />
          <CardBody className="p-0">
            <ul className="divide-y divide-line">
              {data.items.map((alert) => (
                <AlertRow key={alert.id} alert={alert} />
              ))}
            </ul>
          </CardBody>
        </Card>
      )}
    </div>
  );
}

function AlertRow({ alert }: { alert: Alert }) {
  const delivered = alert.status === "sent";
  return (
    <li className="px-4 py-3">
      <div className="flex flex-wrap items-center gap-2 text-2xs text-ink-subtle">
        <Chip tone={alert.kind === "immediate" ? "cost" : "neutral"}>{titleCase(alert.kind)}</Chip>
        <Chip tone={delivered ? "saving" : "caution"}>{titleCase(alert.status)}</Chip>
        <span title={fullDate(alert.sentAt)}>{ago(alert.sentAt)}</span>
        <span className="ml-auto">
          {alert.itemCount} item{alert.itemCount === 1 ? "" : "s"}
        </span>
      </div>
      {alert.subject && <p className="mt-1 text-sm font-medium">{alert.subject}</p>}
      {alert.items.length > 0 && (
        <ul className="mt-1 space-y-0.5">
          {alert.items.map((item) => (
            <li key={item.articleId} className="text-xs text-ink-muted">
              <Link href={`/feed/${item.articleId}`} className="hover:underline">
                {item.title}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

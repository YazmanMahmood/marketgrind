"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import {
  Button,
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
import type { Issue, NewsletterSchedule, NextIssue } from "@/lib/types";

/**
 * Newsletters.
 *
 * The digest itself, as opposed to the Alerts page, which is the log of
 * what was sent. Three things, top to bottom:
 *
 *   - when the next issue goes, or why it will not;
 *   - the next issue as it would go right now, which is the email rendered
 *     by the same templates from the same composition the sender uses, so
 *     the screen and the inbox cannot disagree;
 *   - every issue already sent, each readable again in the form it went.
 *
 * The email is shown in a frame rather than re-laid-out as page markup,
 * because the point is to show what the inbox gets, table layout and all.
 * The frame has no script permission; the markup is ours and carries no
 * publisher text, which the alert tests enforce.
 */
export default function NewslettersPage() {
  const { data, isLoading, error } = useQuery({
    queryKey: ["newsletters"],
    queryFn: () => api.newsletters({ limit: 30 }),
  });

  if (isLoading) return <Skeleton className="h-96" />;
  if (error || !data) {
    return (
      <Empty title="Could not load your newsletters." hint={(error as Error | null)?.message} />
    );
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Newsletters"
        lede="Your digest as it stands: the next issue as it would go now, and every issue already sent."
        action={
          <Link href="/settings" className="text-xs text-ink-subtle hover:text-ink">
            Change the hour →
          </Link>
        }
      />

      <ScheduleCard schedule={data.schedule} />

      {data.next ? (
        <NextIssueCard issue={data.next} schedule={data.schedule} />
      ) : (
        <Empty
          title="The next issue is empty so far."
          hint={`An issue carries whatever matched you in the last few days and has not been emailed, plus anything your watched companies posted in the last day. Right now that is nothing, so no email would go at ${hourLabel(data.schedule.hour)}.`}
        />
      )}

      {data.issues.length === 0 ? (
        <Empty
          title="No issues sent yet."
          hint="Once a digest has gone out it is listed here and can be read again."
        />
      ) : (
        <Card>
          <CardHeader
            title={`${data.total} issue${data.total === 1 ? "" : "s"} sent`}
            hint="Newest first. One-off urgent alerts are on the Alerts page."
          />
          <CardBody className="p-0">
            <ul className="divide-y divide-line">
              {data.issues.map((issue) => (
                <IssueRow key={issue.id} issue={issue} />
              ))}
            </ul>
          </CardBody>
        </Card>
      )}
    </div>
  );
}

/** "08:00", from the hour the reader chose. */
function hourLabel(hour: number): string {
  return `${String(hour).padStart(2, "0")}:00`;
}

/**
 * The date part of an ISO string with the product's offset, without letting
 * the browser move it into the viewer's own timezone. A reader checking
 * from abroad late at night should still see the day the email goes.
 */
function dayOf(iso: string): string {
  const [year, month, day] = iso.slice(0, 10).split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day)).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });
}

function ScheduleCard({ schedule }: { schedule: NewsletterSchedule }) {
  let chip: React.ReactNode;
  let sentence: string;

  if (schedule.suppressed) {
    chip = <Chip tone="caution">address suppressed</Chip>;
    sentence =
      schedule.suppressedReason === "bounced"
        ? "Your address bounced, so nothing is being sent to it. Change it in settings to start again."
        : "You stopped these emails. Turn them back on in settings to get the next issue.";
  } else if (!schedule.enabled) {
    chip = <Chip>digest off</Chip>;
    sentence = "The daily digest is off. Turn it on in settings and it goes at the hour you choose.";
  } else if (schedule.nextAt) {
    chip = <Chip tone="saving">digest on</Chip>;
    sentence = `The next issue goes ${dayOf(schedule.nextAt)} at ${hourLabel(schedule.hour)}, Pakistan time.`;
  } else {
    chip = <Chip tone="saving">digest on</Chip>;
    sentence = `The digest goes daily at ${hourLabel(schedule.hour)}, Pakistan time.`;
  }

  return (
    <Card>
      <CardBody className="flex flex-wrap items-center gap-3 text-sm">
        {chip}
        <span className="text-ink-muted">{sentence}</span>
      </CardBody>
    </Card>
  );
}

function NextIssueCard({ issue, schedule }: { issue: NextIssue; schedule: NewsletterSchedule }) {
  const parts = [
    `${issue.itemCount} item${issue.itemCount === 1 ? "" : "s"}`,
    issue.urgentCount > 0 ? `${issue.urgentCount} urgent` : null,
    issue.findingCount > 0
      ? `${issue.findingCount} competitor finding${issue.findingCount === 1 ? "" : "s"}`
      : null,
  ].filter(Boolean);

  const goes =
    schedule.suppressed || !schedule.enabled
      ? "This is what would go if email were on."
      : "This is what goes unless something newer arrives first.";

  return (
    <Card>
      <CardHeader title="Next issue" hint={`${parts.join(" · ")} · ${goes}`} />
      <CardBody className="space-y-2">
        <p className="text-sm font-medium">{issue.subject}</p>
        <EmailFrame html={issue.html} title="The next issue, as it would be sent" />
      </CardBody>
    </Card>
  );
}

function IssueRow({ issue }: { issue: Issue }) {
  const [open, setOpen] = useState(false);
  const delivered = issue.status === "sent";

  const rebuilt = useQuery({
    queryKey: ["newsletter-issue", issue.id],
    queryFn: () => api.newsletterIssue(issue.id),
    enabled: open,
  });

  return (
    <li className="px-4 py-3">
      <div className="flex flex-wrap items-center gap-2 text-2xs text-ink-subtle">
        <Chip tone={delivered ? "saving" : "caution"}>{titleCase(issue.status)}</Chip>
        <span title={fullDate(issue.sentAt)}>{ago(issue.sentAt)}</span>
        <span>
          {issue.itemCount} item{issue.itemCount === 1 ? "" : "s"}
        </span>
        <Button
          variant="ghost"
          className="ml-auto px-2 py-0.5 text-xs"
          aria-expanded={open}
          onClick={() => setOpen((value) => !value)}
        >
          {open ? "Close" : "Read again"}
        </Button>
      </div>
      {issue.subject && <p className="mt-1 text-sm font-medium">{issue.subject}</p>}

      {open && (
        <div className="mt-3 space-y-2">
          {rebuilt.isLoading && <Skeleton className="h-40" />}
          {rebuilt.error && (
            <p className="text-xs text-terracotta-ink">
              Could not read this issue again: {(rebuilt.error as Error).message}
            </p>
          )}
          {rebuilt.data && (
            <>
              <p className="text-2xs text-ink-subtle">
                {rebuilt.data.note}
                {rebuilt.data.missing > 0 &&
                  ` ${rebuilt.data.missing} of its articles no longer exist${rebuilt.data.html ? "" : ", so there is nothing left to show"}.`}
              </p>
              {rebuilt.data.html && (
                <EmailFrame
                  html={rebuilt.data.html}
                  title={`Issue sent ${fullDate(issue.sentAt)}, rebuilt`}
                />
              )}
            </>
          )}
        </div>
      )}
    </li>
  );
}

/**
 * The email as the inbox sees it.
 *
 * `sandbox` with no `allow-scripts`: nothing in the message can run. The
 * message sets `<base target="_top">`, so a link leaves the frame rather
 * than loading the whole app inside it, which is what
 * `allow-top-navigation-by-user-activation` permits and only on a click.
 * The frame grows to its content once loaded, which needs same-origin
 * access to the document; this is our own markup, so that is safe.
 */
function EmailFrame({ html, title }: { html: string; title: string }) {
  const [height, setHeight] = useState(480);

  return (
    <iframe
      title={title}
      srcDoc={html}
      sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox allow-top-navigation-by-user-activation"
      className="w-full rounded-md border border-line bg-white"
      style={{ height }}
      onLoad={(event) => {
        const body = event.currentTarget.contentDocument?.body;
        if (body) setHeight(Math.max(240, body.scrollHeight + 16));
      }}
    />
  );
}

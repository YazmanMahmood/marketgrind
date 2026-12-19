"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";

import { EventCard } from "@/components/event-card";
import { CompanyNotesCard } from "@/components/notes-share";
import { RegistryLinks } from "@/components/registry-links";
import { SocialPanel } from "@/components/social-panel";
import {
  Badge,
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  EvidenceQuote,
  PageHeader,
  SkeletonCard,
} from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { fullDate, label, safeHttpUrl } from "@/lib/format";

/**
 * One watched company on one page: what is known, with where it came from.
 *
 * The record (type, scale, website and its weekly check), the timeline of
 * developments read out of articles with the quoted sentence, the news
 * that names it from the reader's own feed, and what the company announces
 * on its own website and accounts. Every line links to its source; nothing
 * here is inferred. Reached from Competitors, Today and the palette; the
 * menu does not grow.
 */
export default function CompetitorProfilePage() {
  const params = useParams<{ id: string }>();
  const id = Number(params.id);

  const company = useQuery({ queryKey: ["competitor", id], queryFn: () => api.competitor(id) });
  const timeline = useQuery({
    queryKey: ["competitor-developments", id],
    queryFn: () => api.competitorDevelopments(id),
  });
  const name = company.data?.name;
  const news = useQuery({
    queryKey: ["feed", { q: name, limit: 10 }],
    queryFn: () => api.feed({ q: name, limit: 10 }),
    enabled: Boolean(name),
  });

  if (company.isLoading) {
    return (
      <div className="space-y-5">
        <SkeletonCard />
        <SkeletonCard />
      </div>
    );
  }
  if (company.error || !company.data) {
    return (
      <EmptyState
        title="That company is not one you watch."
        action={
          <Link href="/competitors" className="text-body font-medium underline underline-offset-2">
            Back to competitors
          </Link>
        }
      />
    );
  }

  const record = company.data;
  const site = safeHttpUrl(record.website);
  const developments = timeline.data ?? [];
  const items = news.data?.items ?? [];

  return (
    <div className="space-y-5">
      <Link
        href="/competitors"
        className="inline-flex min-h-10 items-center gap-1 text-small text-text-subtle hover:text-text"
      >
        <ArrowLeft className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
        Competitors
      </Link>
      <PageHeader
        title={record.name}
        lede={[
          record.sector ? label(record.sector) : null,
          record.location,
          record.relationship !== "competitor" ? `Your ${record.relationship}` : null,
        ]
          .filter(Boolean)
          .join(" · ")}
      />

      <div className="flex flex-wrap gap-1.5">
        {record.competitorType !== "unknown" && <Badge>{label(record.competitorType)}</Badge>}
        {record.scale !== "unknown" && (
          <Badge>{record.scale === "peer" ? "A peer" : "Market leader"}</Badge>
        )}
        <Badge tone={record.status === "confirmed" ? "positive" : "neutral"}>{label(record.status)}</Badge>
        {(record.flags ?? []).map((flag) => (
          <Badge key={flag} tone="negative">
            {flag}
          </Badge>
        ))}
      </div>

      <Card>
        <CardHeader title="On record" help="What we hold about the company and where each part came from." />
        <CardBody>
          <dl className="grid gap-3 sm:grid-cols-2">
            <div>
              <dt className="text-small text-text-subtle">Website</dt>
              <dd className="text-body">
                {site ? (
                  <a
                    href={site}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 underline underline-offset-2"
                  >
                    {record.website}
                    <ExternalLink className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
                  </a>
                ) : (
                  "Not given yet"
                )}
              </dd>
              {site && (
                <dd className="text-small text-text-subtle">
                  Weekly check: {label(record.verificationStatus)}
                  {record.lastVerifiedAt ? `, ${fullDate(record.lastVerifiedAt)}` : ""}
                </dd>
              )}
            </div>
            <div>
              <dt className="text-small text-text-subtle">In the reporting we collected</dt>
              <dd className="text-body">
                {record.mentions} {record.mentions === 1 ? "mention" : "mentions"}
                {record.lastMentionedAt ? `, last ${fullDate(record.lastMentionedAt)}` : ""}
              </dd>
            </div>
            {record.evidenceLevel === "observed" && record.evidenceArticleId && (
              <div className="sm:col-span-2">
                <dt className="text-small text-text-subtle">Why it is on your list</dt>
                <dd className="text-body">
                  Named in{" "}
                  <Link href={`/feed/${record.evidenceArticleId}`} className="underline underline-offset-2">
                    {record.evidenceSnippet ?? "an article we collected"}
                  </Link>
                </dd>
              </div>
            )}
          </dl>
        </CardBody>
      </Card>

      <Card>
        <CardHeader
          title="Timeline"
          hint={`${developments.length} ${developments.length === 1 ? "development" : "developments"}`}
          help="Read out of articles, each with the sentence it came from. Reported means an article said it; assessed is our reading of what it said."
        />
        <CardBody>
          {developments.length === 0 ? (
            <p className="py-4 text-center text-body text-text-subtle">
              Nothing has been read out of the reporting about them yet.
            </p>
          ) : (
            <ol className="divide-y divide-border">
              {developments.map((development) => (
                <li key={development.id} className="py-3">
                  <p className="text-small text-text-subtle">
                    {development.occurredOn ? fullDate(development.occurredOn) : "Date not stated"} ·{" "}
                    {label(development.kind)} · {label(development.verification)}
                  </p>
                  <p className="mt-0.5 text-body font-medium">{development.headline}</p>
                  {development.evidence ? (
                    <EvidenceQuote
                      quote={development.evidence}
                      sourceName={development.sourceName ?? "Source"}
                      sourceUrl={`/feed/${development.articleId}`}
                    />
                  ) : (
                    <Link
                      href={`/feed/${development.articleId}`}
                      className="text-small underline underline-offset-2"
                    >
                      {development.sourceName ?? "Source"}
                    </Link>
                  )}
                </li>
              ))}
            </ol>
          )}
        </CardBody>
      </Card>

      <CompanyNotesCard companyId={id} />

      <RegistryLinks name={record.name} />

      <Card>
        <CardHeader title="In your feed" help="Items from your own feed that name this company, newest first." />
        <CardBody className="py-1">
          {items.length === 0 ? (
            <p className="py-4 text-center text-body text-text-subtle">Nothing in your feed names them yet.</p>
          ) : (
            items.map((event) => <EventCard key={event.id} event={event} />)
          )}
        </CardBody>
      </Card>

      {site ? (
        <SocialPanel companyId={record.id} companyName={record.name} />
      ) : (
        <p className="text-small text-text-subtle">
          Their own announcements and accounts are read from their website, and we do not have it
          yet. Add it on the{" "}
          <Link href="/competitors" className="underline underline-offset-2">
            Competitors page
          </Link>
          .
        </p>
      )}
    </div>
  );
}

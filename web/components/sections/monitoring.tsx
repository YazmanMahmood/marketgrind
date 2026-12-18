"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Loader2 } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import {
  Button,
  Card,
  CardBody,
  CardHeader,
  Badge,
  EmptyState,
  PageHeader,
  Segmented,
  SkeletonCard,
} from "@/components/ui/primitives";
import { ApiError, api } from "@/lib/api";
import type { MonitoringRule } from "@/lib/types";

const WINDOW_LABELS: Record<number, string> = {
  30: "30 days",
  90: "3 months",
  180: "6 months",
  365: "1 year",
};

/**
 * What each rule is, in the reader's words. The order on the page is the
 * API's, which is the matcher's: the first rule that fits an article is
 * the reason the reader is told.
 */
const RULES: Record<string, { title: string; what: string; nothing: string }> = {
  company: {
    title: "A company you track",
    what: "Named in the article, by any spelling you gave us.",
    nothing: "You are not tracking any company yet.",
  },
  dependency: {
    // Buy *or sell*: the matcher reads the products a business makes beside
    // the materials it buys, because a price move in either reaches them.
    // A weaving mill saw "greige fabric" listed under "something you buy".
    title: "Something you buy or sell",
    what: "A material you buy or a product you sell that the article names a price or supply change for.",
    nothing: "Nothing is listed as something you buy or sell.",
  },
  city: {
    title: "A city you operate in",
    what: "A closure, protest or disruption the article places in one of your cities.",
    nothing: "No cities are listed.",
  },
  industry: {
    title: "Your own sector",
    what: "The article is about your industry, as the analysis labelled it.",
    nothing: "No industry is set.",
  },
  keyword: {
    title: "A term you asked us to watch",
    what: "The term appears in the headline. Headlines only: a term buried in paragraph nine is not what a piece is about.",
    nothing: "You have not asked us to watch any terms.",
  },
  topic: {
    title: "A topic you follow",
    what: "The article's main topic is one you ticked. Commodity prices reach you only for the commodities you buy, which is the rule above.",
    nothing: "You follow no topics.",
  },
};

/**
 * Monitoring Settings.
 *
 * The six rules that decide what reaches this reader, each shown as what
 * it is watching right now and how often it has fired. Most inputs are
 * edited on the pages that own them (the watchlist, the business profile);
 * the terms to watch for are edited here, because until now nothing let a
 * reader change them after sign-up.
 *
 * The counts are the point. "Too much" and "nothing arrives" are the two
 * complaints a monitoring product gets, and both come down to one rule.
 */
function MonitoringPage({ embedded = false }: { embedded?: boolean }) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const days = Number(params.get("days") ?? "30") || 30;

  const { data, isLoading, error } = useQuery({
    queryKey: ["monitoring", days],
    queryFn: () => api.monitoring({ days }),
  });

  function setDays(value: number) {
    const next = new URLSearchParams(params.toString());
    if (value === 30) next.delete("days");
    else next.set("days", String(value));
    const query = next.toString();
    router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
  }

  if (isLoading) return <SkeletonCard lines={6} />;
  if (error || !data) {
    return <EmptyState title="Could not load your monitoring rules." description={(error as Error | null)?.message} />;
  }

  const period = WINDOW_LABELS[data.windowDays] ?? `${data.windowDays} days`;

  return (
    <div className="space-y-5">
      <PageHeader
        as={embedded ? "h2" : "h1"}
        id="monitoring"
        title={embedded ? "Monitoring rules" : "Monitoring"}
        lede={
          <>
            The six rules that decide what reaches you, in the order we try them. An article
            is matched by the first rule that fits.{" "}
            {data.total > 0
              ? `${data.total} item${data.total === 1 ? "" : "s"} matched you in the last ${period}.`
              : `Nothing matched you in the last ${period}.`}
          </>
        }
        action={
          <Segmented
            label="Period"
            options={(data.windowChoices.length ? data.windowChoices : [30]).map((choice) => ({
              value: choice,
              label: WINDOW_LABELS[choice] ?? `${choice} days`,
            }))}
            value={data.windowDays}
            onChange={setDays}
          />
        }
      />

      <ol className="space-y-3">
        {data.rules.map((rule, index) =>
          rule.reason === "keyword" ? (
            <KeywordsCard key={rule.reason} rule={rule} index={index + 1} initial={data.keywordsText} />
          ) : (
            <RuleCard key={rule.reason} rule={rule} index={index + 1} />
          )
        )}
      </ol>
    </div>
  );
}

function Fired({ rule }: { rule: MonitoringRule }) {
  if (rule.matched === 0) {
    return <span className="text-min text-text-subtle">did not fire</span>;
  }
  return (
    <span className="text-min text-text-subtle">
      fired {rule.matched} time{rule.matched === 1 ? "" : "s"}
      {rule.top.length > 0 && (
        <>
          {" · "}
          {rule.top.map((hit, i) => (
            <span key={hit.value}>
              {i > 0 && ", "}
              {hit.value} ({hit.count})
            </span>
          ))}
        </>
      )}
    </span>
  );
}

function Terms({ rule }: { rule: MonitoringRule }) {
  const copy = RULES[rule.reason];
  if (rule.terms.length === 0 && rule.defaultTerms.length === 0) {
    return <p className="text-body text-text-muted">{copy?.nothing ?? "Nothing set."}</p>;
  }
  return (
    <div className="flex flex-wrap gap-1.5">
      {rule.terms.map((term) => (
        <Badge key={term} tone="positive">
          {term}
        </Badge>
      ))}
      {rule.defaultTerms.map((term) => (
        <Badge key={`default-${term}`}>{term}</Badge>
      ))}
    </div>
  );
}

function RuleCard({ rule, index }: { rule: MonitoringRule; index: number }) {
  const copy = RULES[rule.reason] ?? { title: rule.reason, what: "", nothing: "Nothing set." };
  return (
    <li>
      <Card>
        <CardHeader
          title={`${index}. ${copy.title}`}
          hint={copy.what}
          action={
            rule.editAt && (
              <Link href={rule.editAt} className="shrink-0 text-small text-text-subtle hover:text-text">
                Change →
              </Link>
            )
          }
        />
        <CardBody className="space-y-2">
          <Terms rule={rule} />
          {rule.defaultTerms.length > 0 && (
            <p className="text-min text-text-subtle">
              Plain chips come from your industry; you did not type them, but they reach you.
            </p>
          )}
          <Fired rule={rule} />
        </CardBody>
      </Card>
    </li>
  );
}

/**
 * The one rule edited here. The draft is adopted from the server's answer
 * after a save, not from props on every refetch, for the reason the
 * settings page gives: a refetch must not wipe what somebody is typing.
 */
function KeywordsCard({ rule, index, initial }: { rule: MonitoringRule; index: number; initial: string }) {
  const copy = RULES.keyword;
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState(initial);

  const save = useMutation({
    mutationFn: (keywords: string) => api.saveKeywords(keywords),
    onSuccess: (saved) => {
      setDraft(saved.terms.join(", "));
      queryClient.invalidateQueries({ queryKey: ["monitoring"] });
      queryClient.invalidateQueries({ queryKey: ["feed"] });
    },
  });

  const message =
    save.error instanceof ApiError
      ? save.error.message
      : save.error
        ? "That did not save."
        : null;

  return (
    <li>
      <Card>
        <CardHeader title={`${index}. ${copy.title}`} hint={copy.what} />
        <CardBody className="space-y-2">
          <label className="block">
            <span className="text-small font-medium text-text-muted">Terms to watch for</span>
            <textarea
              value={draft}
              onChange={(inputEvent) => setDraft(inputEvent.target.value)}
              rows={3}
              placeholder="One per line or comma-separated: tender notice, CPEC, ring road"
              className="mt-1 w-full rounded-control border border-border bg-surface px-2.5 py-1.5 text-body outline-none focus:border-border-control"
            />
            <span className="mt-0.5 block text-min text-text-subtle">
              Matched against headlines, whatever the case. Terms under three letters are dropped.
            </span>
          </label>
          <Fired rule={rule} />
          <div className="flex flex-wrap items-center gap-3 border-t border-border pt-3">
            <Button variant="primary" onClick={() => save.mutate(draft)} disabled={save.isPending}>
              {save.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              Save terms
            </Button>
            {save.isSuccess && !save.error && (
              <span className="inline-flex items-center gap-1 text-small text-positive-text">
                <Check className="h-3.5 w-3.5" />
                {save.data.message}
              </span>
            )}
            {message && (
              <span role="alert" className="text-small text-negative-text">
                {message}
              </span>
            )}
          </div>
        </CardBody>
      </Card>
    </li>
  );
}

export function MonitoringSection({ embedded = false }: { embedded?: boolean }) {
  return (
    <Suspense fallback={<SkeletonCard lines={6} />}>
      <MonitoringPage embedded={embedded} />
    </Suspense>
  );
}

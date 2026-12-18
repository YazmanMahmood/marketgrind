"use client";

import { useMutation, useQuery } from "@tanstack/react-query";

import { PostReachChart } from "@/components/charts";
import {
  Card,
  CardBody,
  CardHeader,
  Button,
  Badge,
  EmptyState,
  Skeleton,
} from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { figure, fullDate, label, percent, safeHttpUrl } from "@/lib/format";
import type {
  CompanyNotice,
  SocialEngagement,
  SocialFinding,
  SocialProfile,
  SocialPost,
} from "@/lib/types";

/**
 * What a competitor has been announcing, and the honest reason most of their
 * accounts are quiet.
 *
 * **Findings lead, posts follow.** A list of video titles is raw material; a
 * reader wants "they commissioned a second line at Pezu". The titles stay
 * underneath, because a finding is a reading of a post and a reader should
 * always be one click from the post.
 *
 * **Every finding says whose claim it is.** These are read out of posts the
 * company published about itself, which makes them good evidence that an
 * announcement was made and weak evidence that it was true. The panel says
 * "they said" rather than asserting it, prints the words it was read from
 * underneath, and labels an assessment as one.
 *
 * **The limitations are not an apology.** Three of the five platforms forbid
 * or charge for reading another company's page, a fourth needs a key
 * somebody has not created yet, and from a blank panel all four look
 * identical — and identical to a bug. So every account says which it is, and
 * the one a reader can fix this afternoon reads differently from the one
 * nobody can fix at all. The same applies to an empty findings list: not
 * collected, not yet analysed, and analysed with nothing to report are three
 * different states, and the backend names which.
 */
export function SocialPanel({
  companyId,
  companyName,
}: {
  companyId: number;
  companyName: string;
}) {
  const { data, isLoading, error } = useQuery({
    queryKey: ["competitor-social", companyId],
    queryFn: () => api.competitorSocial(companyId),
  });

  if (isLoading) return <Skeleton className="h-40" />;
  if (error || !data) return null;

  return (
    <Card>
      <CardHeader
        title={`${companyName} — what they are announcing`}
        help="Read from their own website and from accounts it links to. What a company says about itself, not what anyone has confirmed."
      />
      <CardBody className="space-y-4">
        <NoticeList notices={data.notices} limitation={data.noticesLimitation} />

        {data.findings.length > 0 ? (
          <ul className="divide-y divide-border">
            {data.findings.map((finding) => (
              <li key={finding.id} className="py-3 first:pt-0">
                <FindingRow finding={finding} />
              </li>
            ))}
          </ul>
        ) : (
          data.profiles.length > 0 && (
            <EmptyState
              title="Nothing announced"
              description={data.findingsLimitation || undefined}
            />
          )
        )}

        {data.profiles.length === 0 && (
          <EmptyState
            title="No accounts verified"
            description={data.limitation || "Nothing found on their website yet."}
          />
        )}

        {data.profiles.length > 0 && (
          <div className="border-t border-border pt-3">
            <p className="mb-2 text-min uppercase tracking-wide text-text-subtle">
              Where they post
            </p>
            <div className="space-y-3">
              {data.profiles.map((profile) => (
                <ProfileRow key={profile.id} profile={profile} />
              ))}
            </div>
          </div>
        )}

        <LatestPostsCheck companyId={companyId} />

        {data.engagement && (
          <EngagementRow engagement={data.engagement} posts={data.posts} />
        )}

        {data.posts.length > 0 && (
          <div className="border-t border-border pt-3">
            <p className="mb-2 text-min uppercase tracking-wide text-text-subtle">
              Most recent posts
            </p>
            <ul className="divide-y divide-border">
              {data.posts.map((post) => (
                <li key={post.id} className="py-2 first:pt-0 last:pb-0">
                  <a
                    href={safeHttpUrl(post.url)}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-body hover:underline"
                  >
                    {post.title ?? post.url}
                  </a>
                  <p className="mt-0.5 text-min text-text-subtle">
                    {fullDate(post.publishedAt)}
                  </p>
                </li>
              ))}
            </ul>
          </div>
        )}
      </CardBody>
    </Card>
  );
}

/**
 * What their website is saying right now, and what it said until recently.
 *
 * A notice is their wording, taken from their page, with the page linked.
 * Still-showing ones lead, marked as such; one that has come down is kept
 * for a while and says when it went, because a competitor back on their
 * feet is as worth knowing as one that is down. Nothing here was written by
 * a model, so there is no "our reading" label to give.
 *
 * Rendered in all three states — notices, none with a reason, none because
 * there is no site — rather than hidden when empty, for the same reason as
 * every other panel: a blank where a section should be looks like a bug.
 */
function NoticeList({
  notices,
  limitation,
}: {
  notices: CompanyNotice[];
  limitation: string;
}) {
  return (
    <div>
      <p className="mb-2 text-min uppercase tracking-wide text-text-subtle">
        On their website
      </p>
      {notices.length === 0 ? (
        <p className="text-small text-text-muted">{limitation || "Nothing posted."}</p>
      ) : (
        <ul className="divide-y divide-border">
          {notices.map((notice) => (
            <li key={notice.id} className="py-2 first:pt-0 last:pb-0">
              <div className="flex flex-wrap items-center gap-2">
                {notice.stillUp ? (
                  <Badge tone="negative">showing now</Badge>
                ) : (
                  <Badge>taken down {fullDate(notice.goneAt)}</Badge>
                )}
                <span className="text-min text-text-subtle">
                  since {fullDate(notice.firstSeenAt)}
                </span>
              </div>
              <blockquote className="mt-1 border-s-2 border-border ps-2 text-body text-text">
                “{notice.text}”
              </blockquote>
              <p className="mt-1 text-min text-text-subtle">
                In their words, on{" "}
                <a
                  href={safeHttpUrl(notice.url)}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="hover:underline"
                >
                  their own page
                </a>
              </p>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function FindingRow({ finding }: { finding: SocialFinding }) {
  // `reported` means they stated it plainly; `assessed` means the model read
  // it from how the post is written. Neither means anyone confirmed it, so
  // only the weaker of the two is marked — labelling both would make the
  // distinction invisible, and labelling neither would hide it.
  const assessed = finding.verification === "assessed";

  return (
    <div>
      <div className="flex flex-wrap items-center gap-2">
        <Badge>{label(finding.kind)}</Badge>
        {assessed && <Badge tone="attention">our reading</Badge>}
        {finding.location && (
          <span className="text-min text-text-subtle">{finding.location}</span>
        )}
        <span className="ms-auto text-min text-text-subtle">
          {fullDate(finding.occurredOn)}
        </span>
      </div>

      <p className="mt-1 text-body">{finding.headline}</p>

      {finding.evidence && (
        <blockquote className="mt-1 border-s-2 border-border ps-2 text-small text-text-muted">
          “{finding.evidence}”
        </blockquote>
      )}

      <p className="mt-1 text-min text-text-subtle">
        They said this on{" "}
        <a
          href={safeHttpUrl(finding.postUrl)}
          target="_blank"
          rel="noopener noreferrer"
          className="hover:underline"
        >
          {finding.platformLabel}
        </a>
      </p>
    </div>
  );
}

function ProfileRow({ profile }: { profile: SocialProfile }) {
  // An account that may be read and has posts is working. One that may be
  // read and has none is waiting on a key or a collection run. One that may
  // not be read will never have any, and saying so is kinder than leaving
  // somebody to wonder which of the three they are looking at.
  const blocked = profile.collectionLimitation !== "";

  return (
    <div>
      <div className="flex flex-wrap items-center gap-2">
        <Badge>{profile.platformLabel}</Badge>
        <a
          href={safeHttpUrl(profile.url)}
          target="_blank"
          rel="noopener noreferrer"
          className="text-body hover:underline"
        >
          {profile.handle}
        </a>
        {/* A search result is not the company saying "this is ours". The
            difference is the whole claim the panel makes, so it is said
            beside the handle rather than left to the note underneath. */}
        {profile.verification !== "declared" && (
          <Badge tone="attention">found by search, not verified</Badge>
        )}
        {profile.postCount > 0 ? (
          <span className="text-min text-text-subtle">
            {profile.postCount} post{profile.postCount === 1 ? "" : "s"}
          </span>
        ) : (
          <Badge tone={blocked ? "neutral" : "attention"}>
            {blocked ? "cannot be collected" : "nothing collected yet"}
          </Badge>
        )}
      </div>

      {blocked && (
        <p className="mt-1 text-small text-text-muted">{profile.collectionLimitation}</p>
      )}
      {!blocked && profile.setupRequired && (
        <p className="mt-1 text-small text-text-muted">{profile.setupRequired}</p>
      )}

      {profile.evidenceUrl && (
        <p className="mt-1 text-min text-text-subtle">
          Verified from{" "}
          <a
            href={safeHttpUrl(profile.evidenceUrl)}
            target="_blank"
            rel="noopener noreferrer"
            className="hover:underline"
          >
            their own website
          </a>
          {profile.verifiedAt && <> · checked {fullDate(profile.verifiedAt)}</>}
        </p>
      )}
    </div>
  );
}

/**
 * How their audience is responding.
 *
 * Arithmetic over the metrics stored against the posts above — no model
 * anywhere near it, which is why it can be on a page load at all.
 *
 * The whole component is about not overstating. A figure is a median and is
 * labelled "typical" rather than "average", because one video that travelled
 * is not a channel's reach. A direction is only shown when there were enough
 * posts to support one, and `limitation` is rendered at the same weight as
 * the figures rather than tucked away — a reader who cannot see that a
 * number rests on three posts out of twenty will read it as all twenty.
 */
function EngagementRow({
  engagement,
  posts,
}: {
  engagement: SocialEngagement;
  posts: SocialPost[];
}) {
  const { views, likes, comments, direction, change } = engagement;
  const figures = [
    { label: "Views", figure: views },
    { label: "Likes", figure: likes },
    { label: "Comments", figure: comments },
  ].filter((entry) => entry.figure !== null);

  return (
    <div className="border-t border-border pt-3">
      <p className="mb-2 text-min uppercase tracking-wide text-text-subtle">
        How their audience responds
      </p>

      {figures.length > 0 && (
        <div className="flex flex-wrap gap-x-6 gap-y-2">
          {figures.map(({ label, figure: measured }) => (
            <div key={label}>
              <p className="text-min text-text-subtle">Typical {label.toLowerCase()}</p>
              <p className="tabular text-body font-medium">
                {figure(measured!.typical)}
              </p>
              {/* The denominator travels with the measured. Separating them is
                  how "typical views" quietly becomes a claim about every
                  post rather than about the three that carried a count. */}
              <p className="text-min text-text-subtle">
                from {measured!.counted} post{measured!.counted === 1 ? "" : "s"}
              </p>
            </div>
          ))}

          {engagement.cadenceDays !== null && (
            <div>
              <p className="text-min text-text-subtle">Posts about every</p>
              <p className="tabular text-body font-medium">
                {engagement.cadenceDays} days
              </p>
            </div>
          )}
        </div>
      )}

      {direction && (
        <p className="mt-2 text-small">
          <Badge tone={direction === "falling" ? "attention" : "neutral"}>
            {direction}
          </Badge>{" "}
          <span className="text-text-muted">
            {direction === "steady"
              ? "against their own earlier posts"
              : `${percent(Math.abs(change ?? 0))} against their own earlier posts`}
          </span>
        </p>
      )}

      {engagement.bestPostUrl && (
        <p className="mt-2 text-min text-text-subtle">
          Their furthest-travelling post reached{" "}
          {figure(engagement.bestPostViews)} views —{" "}
          <a
            href={safeHttpUrl(engagement.bestPostUrl)}
            target="_blank"
            rel="noopener noreferrer"
            className="underline hover:text-text"
          >
            see it
          </a>
          .
        </p>
      )}

      {engagement.limitation && (
        <p className="mt-2 text-min text-text-subtle">{engagement.limitation}</p>
      )}

      {/* Each counted post as a bar, in the order they went up. The chart
          draws nothing with fewer than two counted posts, so the figures
          above are never contradicted by a picture of one bar. */}
      <div className="mt-3">
        <PostReachChart posts={posts} />
      </div>
    </div>
  );
}


/**
 * "Check latest posts": one live Google search through Gemini, when the
 * reader asks, and the answer shown to them and nowhere else.
 *
 * A mutation rather than a query, on purpose. A query would run on load,
 * be cached, and be shared between tabs -- three things the Gemini API
 * terms forbid for grounded results. Each item says whether its link was
 * in the search results or is the model's own; the summary is labelled as
 * an AI summary; the Search Suggestions block is Google's, rendered as
 * returned inside a sandboxed frame so it can neither read this page nor
 * be restyled by it. Nothing here tracks a click.
 */
function LatestPostsCheck({ companyId }: { companyId: number }) {
  const check = useMutation({ mutationFn: () => api.checkLatestPosts(companyId) });
  const result = check.data;

  return (
    <div className="border-t border-border pt-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="text-min uppercase tracking-wide text-text-subtle">Latest posts</p>
          <p className="text-small text-text-muted">
            A live Google search for what they posted recently. Shown to you now and not kept.
          </p>
        </div>
        <Button onClick={() => check.mutate()} disabled={check.isPending}>
          {check.isPending ? "Checking…" : result ? "Check again" : "Check latest posts"}
        </Button>
      </div>

      {check.error && (
        <p role="alert" className="mt-2 text-small text-negative-text">
          {check.error instanceof Error ? check.error.message : "The check did not complete."}
        </p>
      )}

      {result && (
        <div className="mt-3 space-y-3" aria-live="polite">
          {result.limited ? (
            <p className="text-small text-text-muted">{result.limitation}</p>
          ) : result.posts.length === 0 ? (
            <p className="text-small text-text-muted">
              {result.limitation || "Nothing recent was found."}
            </p>
          ) : (
            <>
              <ul className="divide-y divide-border">
                {result.posts.map((item) => (
                  <li key={item.url} className="py-2 first:pt-0">
                    <div className="flex flex-wrap items-center gap-2 text-min text-text-subtle">
                      <Badge>{item.platformLabel}</Badge>
                      {item.account && <span>@{item.account}</span>}
                      {!item.byCompany && <span>about them, not by them</span>}
                      {item.publishedAt && (
                        <time dateTime={item.publishedAt}>{fullDate(item.publishedAt)}</time>
                      )}
                      <Badge tone={item.origin === "search" ? "positive" : "attention"}>
                        {item.originLabel}
                      </Badge>
                    </div>
                    {item.text && <p className="mt-1 text-body">{item.text}</p>}
                    <a
                      href={item.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="mt-1 inline-block text-small text-text-subtle underline hover:text-text"
                    >
                      Open the post
                    </a>
                  </li>
                ))}
              </ul>
              {result.summary && (
                <div className="rounded-control bg-bg px-3.5 py-3">
                  <p className="text-min font-medium uppercase tracking-[0.07em] text-text-subtle">
                    {result.summaryLabel}
                  </p>
                  <p className="mt-1 text-body leading-relaxed">{result.summary}</p>
                </div>
              )}
            </>
          )}

          {result.searchSuggestionsHtml && (
            <iframe
              title="Google Search Suggestions"
              sandbox="allow-popups allow-popups-to-escape-sandbox"
              srcDoc={`<!doctype html><base target="_blank">${result.searchSuggestionsHtml}`}
              className="h-14 w-full border-0"
            />
          )}

          {result.checkedAt && (
            <p className="text-min text-text-subtle">
              Checked {fullDate(result.checkedAt)}. Not stored; check again for anything newer.
            </p>
          )}
        </div>
      )}
    </div>
  );
}


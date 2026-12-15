"use client";

import { useQuery } from "@tanstack/react-query";

import { PostReachChart } from "@/components/charts";
import {
  Card,
  CardBody,
  CardHeader,
  Chip,
  Empty,
  Skeleton,
} from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { fullDate, percent, safeHttpUrl, titleCase } from "@/lib/format";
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
          <ul className="divide-y divide-line">
            {data.findings.map((finding) => (
              <li key={finding.id} className="py-3 first:pt-0">
                <FindingRow finding={finding} />
              </li>
            ))}
          </ul>
        ) : (
          data.profiles.length > 0 && (
            <Empty
              title="Nothing announced"
              hint={data.findingsLimitation || undefined}
            />
          )
        )}

        {data.profiles.length === 0 && (
          <Empty
            title="No accounts verified"
            hint={data.limitation || "Nothing found on their website yet."}
          />
        )}

        {data.profiles.length > 0 && (
          <div className="border-t border-line pt-3">
            <p className="mb-2 text-2xs uppercase tracking-wide text-ink-subtle">
              Where they post
            </p>
            <div className="space-y-3">
              {data.profiles.map((profile) => (
                <ProfileRow key={profile.id} profile={profile} />
              ))}
            </div>
          </div>
        )}

        {data.engagement && (
          <EngagementRow engagement={data.engagement} posts={data.posts} />
        )}

        {data.posts.length > 0 && (
          <div className="border-t border-line pt-3">
            <p className="mb-2 text-2xs uppercase tracking-wide text-ink-subtle">
              Most recent posts
            </p>
            <ul className="divide-y divide-line">
              {data.posts.map((post) => (
                <li key={post.id} className="py-2 first:pt-0 last:pb-0">
                  <a
                    href={safeHttpUrl(post.url)}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-sm hover:underline"
                  >
                    {post.title ?? post.url}
                  </a>
                  <p className="mt-0.5 text-2xs text-ink-subtle">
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
      <p className="mb-2 text-2xs uppercase tracking-wide text-ink-subtle">
        On their website
      </p>
      {notices.length === 0 ? (
        <p className="text-xs text-ink-muted">{limitation || "Nothing posted."}</p>
      ) : (
        <ul className="divide-y divide-line">
          {notices.map((notice) => (
            <li key={notice.id} className="py-2 first:pt-0 last:pb-0">
              <div className="flex flex-wrap items-center gap-2">
                {notice.stillUp ? (
                  <Chip tone="cost">showing now</Chip>
                ) : (
                  <Chip>taken down {fullDate(notice.goneAt)}</Chip>
                )}
                <span className="text-2xs text-ink-subtle">
                  since {fullDate(notice.firstSeenAt)}
                </span>
              </div>
              <blockquote className="mt-1 border-l-2 border-line pl-2 text-sm text-ink">
                “{notice.text}”
              </blockquote>
              <p className="mt-1 text-2xs text-ink-subtle">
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
        <Chip>{titleCase(finding.kind)}</Chip>
        {assessed && <Chip tone="caution">our reading</Chip>}
        {finding.location && (
          <span className="text-2xs text-ink-subtle">{finding.location}</span>
        )}
        <span className="ml-auto text-2xs text-ink-subtle">
          {fullDate(finding.occurredOn)}
        </span>
      </div>

      <p className="mt-1 text-sm">{finding.headline}</p>

      {finding.evidence && (
        <blockquote className="mt-1 border-l-2 border-line pl-2 text-xs text-ink-muted">
          “{finding.evidence}”
        </blockquote>
      )}

      <p className="mt-1 text-2xs text-ink-subtle">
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
        <Chip>{profile.platformLabel}</Chip>
        <a
          href={safeHttpUrl(profile.url)}
          target="_blank"
          rel="noopener noreferrer"
          className="text-sm hover:underline"
        >
          {profile.handle}
        </a>
        {/* A search result is not the company saying "this is ours". The
            difference is the whole claim the panel makes, so it is said
            beside the handle rather than left to the note underneath. */}
        {profile.verification !== "declared" && (
          <Chip tone="caution">found by search, not verified</Chip>
        )}
        {profile.postCount > 0 ? (
          <span className="text-2xs text-ink-subtle">
            {profile.postCount} post{profile.postCount === 1 ? "" : "s"}
          </span>
        ) : (
          <Chip tone={blocked ? "neutral" : "caution"}>
            {blocked ? "cannot be collected" : "nothing collected yet"}
          </Chip>
        )}
      </div>

      {blocked && (
        <p className="mt-1 text-xs text-ink-muted">{profile.collectionLimitation}</p>
      )}
      {!blocked && profile.setupRequired && (
        <p className="mt-1 text-xs text-ink-muted">{profile.setupRequired}</p>
      )}

      {profile.evidenceUrl && (
        <p className="mt-1 text-2xs text-ink-subtle">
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
    <div className="border-t border-line pt-3">
      <p className="mb-2 text-2xs uppercase tracking-wide text-ink-subtle">
        How their audience responds
      </p>

      {figures.length > 0 && (
        <div className="flex flex-wrap gap-x-6 gap-y-2">
          {figures.map(({ label, figure }) => (
            <div key={label}>
              <p className="text-2xs text-ink-subtle">Typical {label.toLowerCase()}</p>
              <p className="tabular text-sm font-medium">
                {figure!.typical.toLocaleString()}
              </p>
              {/* The denominator travels with the figure. Separating them is
                  how "typical views" quietly becomes a claim about every
                  post rather than about the three that carried a count. */}
              <p className="text-2xs text-ink-subtle">
                from {figure!.counted} post{figure!.counted === 1 ? "" : "s"}
              </p>
            </div>
          ))}

          {engagement.cadenceDays !== null && (
            <div>
              <p className="text-2xs text-ink-subtle">Posts about every</p>
              <p className="tabular text-sm font-medium">
                {engagement.cadenceDays} days
              </p>
            </div>
          )}
        </div>
      )}

      {direction && (
        <p className="mt-2 text-xs">
          <Chip tone={direction === "falling" ? "caution" : "neutral"}>
            {direction}
          </Chip>{" "}
          <span className="text-ink-muted">
            {direction === "steady"
              ? "against their own earlier posts"
              : `${percent(Math.abs(change ?? 0))} against their own earlier posts`}
          </span>
        </p>
      )}

      {engagement.bestPostUrl && (
        <p className="mt-2 text-2xs text-ink-subtle">
          Their furthest-travelling post reached{" "}
          {engagement.bestPostViews?.toLocaleString()} views —{" "}
          <a
            href={safeHttpUrl(engagement.bestPostUrl)}
            target="_blank"
            rel="noopener noreferrer"
            className="underline hover:text-ink"
          >
            see it
          </a>
          .
        </p>
      )}

      {engagement.limitation && (
        <p className="mt-2 text-2xs text-ink-subtle">{engagement.limitation}</p>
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

"use client";

import { useQuery } from "@tanstack/react-query";

import {
  Card,
  CardBody,
  CardHeader,
  Chip,
  Empty,
  Skeleton,
} from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { fullDate } from "@/lib/format";
import type { SocialProfile } from "@/lib/types";

/**
 * A competitor's social accounts, and the honest reason most of them are
 * quiet.
 *
 * The temptation in this panel is to show the accounts and leave the empty
 * ones empty. That would be the worst version of it: three of the five
 * platforms forbid or charge for reading another company's page, a fourth
 * needs a key somebody has not created yet, and from a blank panel all four
 * look identical — and identical to a bug. So every account says which it
 * is, and the one a reader can fix this afternoon reads differently from
 * the one nobody can fix at all.
 *
 * The evidence link is the other half. Every account here was found on the
 * company's own website, and a link to that page is what lets a reader
 * check rather than trust. An account we cannot evidence never appears,
 * because the backend does not return one.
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
        title={`${companyName} — where they post`}
        hint="Accounts their own website links to. We record an account only when the company has published it as its own."
      />
      <CardBody className="space-y-4">
        {data.profiles.length === 0 && (
          <Empty
            title="No accounts verified"
            hint={data.limitation || "Nothing found on their website yet."}
          />
        )}

        {data.profiles.map((profile) => (
          <ProfileRow key={profile.id} profile={profile} />
        ))}

        {data.posts.length > 0 && (
          <div className="border-t border-line pt-3">
            <p className="mb-2 text-2xs uppercase tracking-wide text-ink-subtle">
              Most recent posts
            </p>
            <ul className="divide-y divide-line">
              {data.posts.map((post) => (
                <li key={post.id} className="py-2 first:pt-0 last:pb-0">
                  <a
                    href={post.url}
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
          href={profile.url}
          target="_blank"
          rel="noopener noreferrer"
          className="text-sm hover:underline"
        >
          {profile.handle}
        </a>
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
            href={profile.evidenceUrl}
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

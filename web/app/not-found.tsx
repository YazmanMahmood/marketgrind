import type { Metadata } from "next";
import Link from "next/link";

import { PublicShell } from "@/components/public-shell";

export const metadata: Metadata = {
  title: "Page not found",
  robots: { index: false, follow: false },
};

/**
 * The page for a URL that is not one.
 *
 * A stranger lands here from a mistyped link and a reader from a bookmark
 * to a page that moved, so it offers both doors: the overview for the one
 * with an account, the landing page for the one without. Nothing here
 * guesses which they are.
 */
export default function NotFound() {
  return (
    <PublicShell>
      <div className="py-10">
        <p className="text-min font-medium tracking-[0.12em] text-text-muted uppercase">404</p>
        <h1 className="mt-2 font-serif text-h1 leading-tight tracking-tight">
          There is no page here.
        </h1>
        <p className="mt-3 max-w-prose text-body text-text-muted">
          The address may have been typed wrongly, or the page it pointed to has moved.
        </p>
        <div className="mt-6 flex flex-wrap gap-3">
          <Link
            href="/overview"
            className="rounded-control bg-primary px-3 py-1.5 text-body font-medium text-on-primary hover:bg-primary/90"
          >
            Go to your overview
          </Link>
          <Link
            href="/"
            className="rounded-control border border-border bg-surface px-3 py-1.5 text-body hover:bg-sunken"
          >
            Back to the start
          </Link>
        </div>
      </div>
    </PublicShell>
  );
}

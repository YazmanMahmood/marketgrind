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
        <p className="text-2xs font-medium tracking-[0.12em] text-ink-muted uppercase">404</p>
        <h1 className="mt-2 font-serif text-3xl leading-tight tracking-tight">
          There is no page here.
        </h1>
        <p className="mt-3 max-w-prose text-sm text-ink-muted">
          The address may have been typed wrongly, or the page it pointed to has moved.
        </p>
        <div className="mt-6 flex flex-wrap gap-3">
          <Link
            href="/overview"
            className="rounded-md bg-charcoal px-3 py-1.5 text-sm font-medium text-ivory hover:bg-charcoal/90"
          >
            Go to your overview
          </Link>
          <Link
            href="/"
            className="rounded-md border border-line bg-paper px-3 py-1.5 text-sm hover:bg-ivory"
          >
            Back to the start
          </Link>
        </div>
      </div>
    </PublicShell>
  );
}

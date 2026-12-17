import Link from "next/link";

import { ThemeToggle } from "@/components/theme-toggle";
import { SITE_NAME } from "@/lib/site";

/**
 * The frame around a page a stranger can read: the landing page, the two
 * policies and the page that says a URL does not exist.
 *
 * Deliberately not the application shell. There is no sidebar to offer
 * someone without an account, and the sign-in page has its own smaller
 * frame. What these pages share is a header with the mark and a way in,
 * and a footer naming the two policies — the two links a visitor has a
 * right to find on every public page, and the two a crawler should.
 */
export function PublicShell({
  children,
  wide = false,
}: {
  children: React.ReactNode;
  wide?: boolean;
}) {
  return (
    <div className="flex min-h-screen flex-col bg-bg">
      <header className="border-b border-border">
        <div className="mx-auto flex h-14 w-full max-w-5xl items-center justify-between px-4 sm:px-6">
          <Link href="/" className="flex items-center gap-2.5">
            <span
              aria-hidden="true"
              className="grid h-7 w-7 place-items-center rounded-full bg-primary font-serif text-body leading-none text-on-primary"
            >
              M
            </span>
            <span className="font-serif text-h3 tracking-tight">{SITE_NAME}</span>
          </Link>
          <nav aria-label="Account" className="flex items-center gap-3">
            <ThemeToggle />
            <Link href="/login" className="text-body text-text-muted hover:text-text">
              Sign in
            </Link>
            <Link
              href="/register"
              className="rounded-control bg-primary px-3 py-1.5 text-body font-medium text-on-primary hover:bg-primary/90"
            >
              Create an account
            </Link>
          </nav>
        </div>
      </header>

      <main
        id="main"
        className={`mx-auto w-full flex-1 px-4 py-10 sm:px-6 ${wide ? "max-w-5xl" : "max-w-3xl"}`}
      >
        {children}
      </main>

      <footer className="border-t border-border">
        <div className="mx-auto flex w-full max-w-5xl flex-wrap items-center justify-between gap-3 px-4 py-5 text-small text-text-muted sm:px-6">
          <p>{SITE_NAME}</p>
          <nav aria-label="Legal" className="flex gap-4">
            <Link href="/privacy" className="hover:text-text">
              Privacy
            </Link>
            <Link href="/terms" className="hover:text-text">
              Terms
            </Link>
          </nav>
        </div>
      </footer>
    </div>
  );
}

/**
 * A long-form page of prose: a title, when it was last changed, and
 * sections with headings. Shared by the two policies so they read the
 * same way and so the heading levels — one h1, then h2s — are right in
 * both without either page having to remember.
 */
export function Prose({
  title,
  updated,
  children,
}: {
  title: string;
  /** An ISO date, shown as written. */
  updated: string;
  children: React.ReactNode;
}) {
  return (
    <article className="space-y-6 text-body leading-relaxed text-text">
      <header>
        <h1 className="font-serif text-h1 leading-tight tracking-tight">{title}</h1>
        <p className="mt-2 text-small text-text-muted">
          Last updated <time dateTime={updated}>{updated}</time>
        </p>
      </header>
      {children}
    </article>
  );
}

export function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-2">
      <h2 className="text-body font-semibold tracking-tight">{title}</h2>
      {children}
    </section>
  );
}

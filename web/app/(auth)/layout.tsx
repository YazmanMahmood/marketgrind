import Link from "next/link";

import { ThemeToggle } from "@/components/theme-toggle";
import { SITE_NAME, SITE_TAGLINE } from "@/lib/site";

/**
 * The two pages you can reach without being signed in.
 *
 * A route group of its own rather than a branch inside the app layout,
 * because that layout's whole job is to call `/api/v1/me` and bounce a 401
 * to sign-in. Rendering the sign-in page underneath it would have the page
 * redirect to itself, and the loop would be the first thing a new user met.
 *
 * No navigation either: there is nothing yet to navigate to, and a sidebar
 * of links that all answer 401 is worse than no sidebar. The two policies
 * are the exception — somebody about to type a password is exactly the
 * person entitled to read what happens to it.
 */
export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="relative grid min-h-screen place-items-center bg-ivory px-4 py-10">
      <ThemeToggle className="absolute top-4 right-4" />
      <main id="main" className="w-full max-w-sm">
        <div className="mb-6 text-center">
          <Link href="/" className="font-serif text-xl tracking-tight">
            {SITE_NAME}
          </Link>
          <p className="mt-1 text-xs text-ink-subtle">{SITE_TAGLINE}</p>
        </div>
        {children}
        <nav aria-label="Legal" className="mt-6 flex justify-center gap-4 text-xs text-ink-subtle">
          <Link href="/privacy" className="hover:text-ink">
            Privacy
          </Link>
          <Link href="/terms" className="hover:text-ink">
            Terms
          </Link>
        </nav>
      </main>
    </div>
  );
}

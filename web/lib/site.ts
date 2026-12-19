/**
 * Facts about this installation that the public pages, the crawler files
 * and the social cards all need, kept in one place so they cannot disagree.
 *
 * `NEXT_PUBLIC_SITE_URL` is the public origin — the address a reader types,
 * and the one search engines should treat as canonical. It is baked into
 * the bundle at build time (the `NEXT_PUBLIC_` prefix is what allows that),
 * so a production build has to be made with it set. Left unset, every
 * absolute URL points at the development server, which is correct for a
 * laptop and wrong for everything else; `docs/deployment.md` says so.
 */

export const SITE_NAME = "MarketGrind";

export const SITE_URL = (process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3000").replace(
  /\/+$/,
  ""
);

export const SITE_TAGLINE = "What moved in your market, and what it costs you.";

export const SITE_DESCRIPTION =
  "Market and competitive intelligence for small and mid-sized businesses in Pakistan " +
  "and the Gulf: a daily feed of developments from local news and official sources, the " +
  "prices you buy, what each change may cost you, and what your competitors are doing.";

/**
 * Where a reader writes to about their data. The policies name it, so it
 * has to be an address somebody reads. Set per installation.
 */
export const CONTACT_EMAIL = process.env.NEXT_PUBLIC_CONTACT_EMAIL ?? "contact@marketgrind.pk";

/**
 * Where this installation's servers and database are, as the privacy page
 * states it ("Frankfurt, Germany"). Set per installation; the default says
 * plainly that it has not been.
 */
export const HOST_REGION = process.env.NEXT_PUBLIC_HOST_REGION || "not yet stated by the operator";

/**
 * The email delivery provider this installation uses and where it
 * processes mail, for the same list. The backend chooses between Resend
 * (United States) and Brevo (European Union) by EMAIL_PROVIDER; this is
 * the operator telling the page which.
 */
export const EMAIL_PROVIDER_REGION =
  process.env.NEXT_PUBLIC_EMAIL_PROVIDER_REGION || "Resend (United States) or Brevo (European Union), whichever the operator configured";

/**
 * The pages a stranger may read, and the only ones a crawler is invited to.
 *
 * Everything else is behind a sign-in and answers 401 to a crawler anyway,
 * but a 401 is still a URL a search engine will try, record and report as
 * an error. Naming the private tree in robots.txt keeps it out of the
 * index and out of the webmaster reports.
 */
export const PUBLIC_ROUTES = ["/", "/login", "/register", "/privacy", "/terms"] as const;

/**
 * Route prefixes that are private: the signed-in application, the JSON
 * API, the two token-authenticated email pages, the admin portal and the
 * framework's own internals. Each entry is a prefix.
 */
export const PRIVATE_PREFIXES = [
  "/api/",
  "/overview",
  "/feed",
  "/competitors",
  "/costs",
  "/market",
  "/ask",
  "/settings",
  "/onboarding",
  "/style-guide",
  // A shared weekly brief: readable by its link for a week, never indexed.
  "/brief/",
  "/join/",
  // The addresses these pages had before the UI rebuild. They redirect,
  // but a crawler that follows an old link must be told no at the old
  // address too, not only at the new one.
  "/facts",
  "/impact",
  "/markets",
  "/opportunities",
  "/companies",
  "/dependencies",
  "/analysis",
  "/reports",
  "/alerts",
  "/newsletters",
  "/sources",
  "/monitoring",
  "/unsubscribe",
  "/admin",
  "/_next/",
] as const;

/**
 * The session cookie the Python application sets. Its presence, not its
 * validity, is all the landing page needs: a stale one is bounced to
 * sign-in by the app layout a moment later.
 */
export const SESSION_COOKIE = "mg_session";

export function absoluteUrl(path: string): string {
  return `${SITE_URL}${path.startsWith("/") ? path : `/${path}`}`;
}

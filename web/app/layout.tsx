import type { Metadata, Viewport } from "next";
import { headers } from "next/headers";
import "./globals.css";
import { Providers } from "@/components/providers";
import { SITE_DESCRIPTION, SITE_NAME, SITE_TAGLINE, SITE_URL } from "@/lib/site";
import { THEME_BOOT_SCRIPT } from "@/lib/theme";

/**
 * What every page inherits.
 *
 * `metadataBase` is the public origin, so the social card and the canonical
 * URLs a page declares come out absolute. The title template puts the
 * product name after the page's own, which is the order a tab strip and a
 * search result both read best in. Pages behind the sign-in override the
 * robots rule to say `noindex`; everything here is the public default.
 */
export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: { default: SITE_NAME, template: `%s · ${SITE_NAME}` },
  description: SITE_DESCRIPTION,
  applicationName: SITE_NAME,
  openGraph: {
    type: "website",
    siteName: SITE_NAME,
    title: SITE_NAME,
    description: SITE_TAGLINE,
    locale: "en_GB",
  },
  twitter: {
    card: "summary_large_image",
    title: SITE_NAME,
    description: SITE_TAGLINE,
  },
  robots: { index: true, follow: true },
  formatDetection: { telephone: false },
};

/** The browser chrome matches the ground in either mode. */
export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f5f4ef" },
    { media: "(prefers-color-scheme: dark)", color: "#1b1b19" },
  ],
};

/**
 * `suppressHydrationWarning` on `<html>` because the boot script sets
 * `data-theme` before React sees the document, and the server did not know
 * which value to write. That is the one attribute allowed to differ, and the
 * flag only covers this element, not its children.
 *
 * The boot script carries the request's nonce (see `proxy.ts`): it is the
 * one inline script this codebase writes, and the content-security policy
 * permits it by that nonce and no other way. Reading the header is what
 * makes every page render per request rather than at build time, which is
 * the documented cost of a nonce and the right trade for an application
 * whose every page is a signed-in reader's own data.
 *
 * The skip link is the first focusable thing on every page. A keyboard
 * reader arriving on a page with a sidebar of eighteen links should not
 * have to tab through them to reach the content; every page's main
 * element carries the id it points at.
 */
export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const nonce = (await headers()).get("x-nonce") ?? undefined;
  return (
    <html lang="en" className="h-full" suppressHydrationWarning>
      <head>
        <script nonce={nonce} dangerouslySetInnerHTML={{ __html: THEME_BOOT_SCRIPT }} />
      </head>
      <body className="min-h-full">
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-md focus:bg-charcoal focus:px-3 focus:py-1.5 focus:text-sm focus:font-medium focus:text-ivory"
        >
          Skip to content
        </a>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}

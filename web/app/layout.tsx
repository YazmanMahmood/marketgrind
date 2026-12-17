import type { Metadata, Viewport } from "next";
import { Inter, Source_Serif_4 } from "next/font/google";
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
    { media: "(prefers-color-scheme: light)", color: "#f7f6f2" },
    { media: "(prefers-color-scheme: dark)", color: "#161715" },
  ],
};

/**
 * The two faces, self-hosted at build time by next/font: Inter for the
 * interface, Source Serif 4 (500 and 600 only) for page titles and the
 * landing hero. Each is exposed as a CSS variable the stylesheet's
 * `--font-sans` and `--font-serif` read, so nothing is fetched at runtime.
 */
const inter = Inter({ subsets: ["latin"], variable: "--font-inter", display: "swap" });
const sourceSerif = Source_Serif_4({
  subsets: ["latin"],
  weight: ["500", "600"],
  variable: "--font-source-serif",
  display: "swap",
});

/**
 * `suppressHydrationWarning` on `<html>` because the boot script adds the
 * `dark` class before React sees the document, and the server did not know
 * whether to write it. That is the one attribute allowed to differ, and the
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
    <html
      lang="en"
      className={`h-full ${inter.variable} ${sourceSerif.variable}`}
      suppressHydrationWarning
    >
      <head>
        <script nonce={nonce} dangerouslySetInnerHTML={{ __html: THEME_BOOT_SCRIPT }} />
      </head>
      <body className="min-h-full">
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:start-3 focus:z-50 focus:rounded-control focus:bg-primary focus:px-3 focus:py-1.5 focus:text-body focus:font-medium focus:text-on-primary"
        >
          Skip to content
        </a>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}

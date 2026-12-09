import type { Metadata, Viewport } from "next";
import "./globals.css";
import { Providers } from "@/components/providers";
import { THEME_BOOT_SCRIPT } from "@/lib/theme";

export const metadata: Metadata = {
  title: "MarketGrind",
  description:
    "Market and competitive intelligence for businesses operating in Pakistan.",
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
 */
export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="h-full" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_BOOT_SCRIPT }} />
      </head>
      <body className="min-h-full">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}

"use client";

import { usePathname } from "next/navigation";
import { useEffect } from "react";

import { NAV, sectionFor, tabFor } from "@/lib/nav";
import { SITE_NAME } from "@/lib/site";

/**
 * The document title of a signed-in page.
 *
 * Every page behind the sign-in is a client component, and a client
 * component cannot export `metadata`. The alternative Next offers — a
 * server `layout.tsx` beside each of twenty pages carrying one line — is
 * twenty files that will drift from the sidebar the first time a page is
 * renamed. The sidebar already knows what every page is called, so the
 * title is read from there and written to the document when the route
 * changes. A page with a better name than the sidebar's (one development,
 * titled by its headline) passes it in.
 *
 * None of this is for search engines, which are told not to index these
 * pages. It is for the tab strip, the history list and the screen reader
 * that announces a page by its title when it loads.
 */
const EXTRA: Record<string, string> = {
  "/onboarding": "Set up your business",
};

export function titleFor(pathname: string): string | null {
  const items = NAV.flatMap((group) => group.items);
  const exact = items.find((item) => item.href === pathname);
  if (exact) return exact.label;
  if (EXTRA[pathname]) return EXTRA[pathname];
  // A tab inside a section is named by both: "Prices · Costs & prices".
  // The section's own root is named by the section alone.
  const section = sectionFor(pathname);
  if (section) {
    const tab = tabFor(pathname);
    if (!tab || tab.href === section.root) return section.label;
    return `${tab.label} · ${section.label}`;
  }
  // Otherwise the longest prefix wins, so /feed/123 is "Feed".
  const prefix = items
    .filter((item) => pathname.startsWith(`${item.href}/`))
    .sort((a, b) => b.href.length - a.href.length)[0];
  return prefix?.label ?? null;
}

export function formatTitle(title: string | null): string {
  return title ? `${title} · ${SITE_NAME}` : SITE_NAME;
}

export function usePageTitle(override?: string | null): void {
  const pathname = usePathname();
  useEffect(() => {
    document.title = formatTitle(override ?? titleFor(pathname));
  }, [pathname, override]);
}

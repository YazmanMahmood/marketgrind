"use client";

import { useQuery } from "@tanstack/react-query";
import { PanelLeftClose, PanelLeftOpen } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useRouter } from "next/navigation";
import { useEffect, useState, useSyncExternalStore } from "react";

import { AccountMenu } from "@/components/account-menu";
import { CommandPalette } from "@/components/command-palette";
import { MobileTabBar } from "@/components/mobile-nav";
import { SectionTabs } from "@/components/section-tabs";
import { ShortcutSheet } from "@/components/shortcut-sheet";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { NAV, type NavItem, sectionFor, tabFor } from "@/lib/nav";
import { titleFor, usePageTitle } from "@/lib/page-title";
import {
  getSidebarCollapsed,
  getSidebarServerSnapshot,
  setSidebarCollapsed,
  subscribeSidebar,
} from "@/lib/sidebar";
import { useShortcuts } from "@/lib/shortcuts";
import type { Me } from "@/lib/types";

/**
 * The application shell.
 *
 * On a desktop: a 240px sidebar with six destinations, the account menu
 * at its foot, collapsible to a 64px rail that is remembered. On a phone:
 * a top bar with the logo, the page's name and the account avatar, and a
 * bottom tab bar. In between, the page, 1120px wide at most, with a
 * section's tabs above it where the page is one of several.
 *
 * Onboarding gets none of this: the logo and a way out, so a new reader
 * is not shown eighteen links to pages that are empty until they finish.
 */
export function Shell({ me, children }: { me: Me | null; children: React.ReactNode }) {
  const pathname = usePathname();
  usePageTitle();
  const collapsed = useSyncExternalStore(
    subscribeSidebar,
    getSidebarCollapsed,
    getSidebarServerSnapshot
  );

  // The unread count for the feed badge, from the feed itself: the total
  // of an unread-only query is the number. One request, a minute's cache,
  // and nothing the API did not already answer.
  const onboarding = pathname === "/onboarding" || pathname.startsWith("/onboarding/");
  const { data: unreadFeed } = useQuery({
    queryKey: ["feed", "unread-count"],
    queryFn: () => api.feed({ unread: true, limit: 1 }),
    staleTime: 60_000,
    enabled: !onboarding,
  });
  const unread = unreadFeed?.total ?? 0;

  // The palette and the shortcut sheet live here so every page has them.
  const router = useRouter();
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [sheetOpen, setSheetOpen] = useState(false);
  useShortcuts({
    "/": () => setPaletteOpen(true),
    "?": () => setSheetOpen(true),
    "g t": () => router.push("/overview"),
    "g f": () => router.push("/feed"),
    "g c": () => router.push("/competitors"),
    "g p": () => router.push("/costs"),
    "g m": () => router.push("/market"),
    "g a": () => router.push("/ask"),
  });
  // Ctrl/Cmd K is a chord, which the shortcuts hook deliberately leaves
  // alone, and it must work from inside a field too.
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteOpen((open) => !open);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  if (onboarding) {
    return <OnboardingFrame>{children}</OnboardingFrame>;
  }

  const section = sectionFor(pathname);
  const tab = tabFor(pathname);
  const pageName = titleFor(pathname)?.split(" · ")[0] ?? "MarketGrind";

  return (
    <div className="flex min-h-screen">
      {/* ---------------------------------------------------------- sidebar */}
      <aside
        className={cn(
          "fixed inset-y-0 start-0 z-40 hidden flex-col border-e border-border bg-surface md:flex",
          "transition-[width] duration-150",
          collapsed ? "w-16" : "w-60"
        )}
      >
        <div className={cn("flex h-16 shrink-0 items-center", collapsed ? "justify-center" : "px-4")}>
          <Link href="/overview" className="flex min-h-10 items-center gap-2.5 overflow-hidden rounded-control">
            <Mark />
            {!collapsed && (
              <span className="truncate font-serif text-h3 font-semibold tracking-tight">MarketGrind</span>
            )}
          </Link>
        </div>

        <nav className="flex-1 overflow-y-auto px-2" aria-label="Main">
          <ul className="space-y-0.5">
            {NAV[0].items.map((item) => (
              <NavRow
                key={item.href}
                item={item}
                active={pathname === item.href || pathname.startsWith(`${item.href}/`)}
                collapsed={collapsed}
                badge={item.badge === "unread" ? unread : 0}
              />
            ))}
          </ul>
        </nav>

        <div className={cn("shrink-0 border-t border-border p-2", collapsed && "flex flex-col items-center gap-1")}>
          <AccountMenu me={me} compact={collapsed} />
          <button
            type="button"
            onClick={() => setSidebarCollapsed(!collapsed)}
            className={cn(
              "grid h-10 w-10 place-items-center rounded-control text-text-muted transition-colors duration-150 hover:bg-sunken hover:text-text",
              !collapsed && "mt-1"
            )}
            aria-label={collapsed ? "Expand navigation" : "Collapse navigation"}
            title={collapsed ? "Expand" : "Collapse"}
          >
            {collapsed ? (
              <PanelLeftOpen className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
            ) : (
              <PanelLeftClose className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
            )}
          </button>
        </div>
      </aside>

      {/* ------------------------------------------------------------- main */}
      <div
        className={cn(
          "flex min-w-0 flex-1 flex-col transition-[padding] duration-150",
          collapsed ? "md:ps-16" : "md:ps-60"
        )}
      >
        <header
          className="sticky z-20 flex h-14 items-center gap-3 border-b border-border bg-surface px-4 md:hidden"
          style={{ top: "env(safe-area-inset-top, 0px)" }}
        >
          <Link href="/overview" className="flex min-h-10 items-center" aria-label="MarketGrind home">
            <Mark />
          </Link>
          <p className="min-w-0 flex-1 truncate text-body font-semibold">{pageName}</p>
          <AccountMenu me={me} compact />
        </header>

        <main id="main" className="flex-1 px-4 py-6 pb-24 md:px-8 md:py-8 md:pb-8">
          <div className="mx-auto w-full max-w-[1120px]">
            {section && tab && (
              <SectionTabs section={section} current={tab.href} className="mb-6" />
            )}
            {children}
          </div>
        </main>

        <MobileTabBar pathname={pathname} unread={unread} />
      </div>
      <CommandPalette open={paletteOpen} onOpenChange={setPaletteOpen} />
      <ShortcutSheet open={sheetOpen} onOpenChange={setSheetOpen} />
    </div>
  );
}

/** The mark: a serif M on a primary disc. The one place the brand is drawn. */
function Mark() {
  return (
    <span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-primary font-serif text-body font-semibold leading-none text-on-primary">
      M
    </span>
  );
}

function NavRow({
  item,
  active,
  collapsed,
  badge,
}: {
  item: NavItem;
  active: boolean;
  collapsed: boolean;
  badge: number;
}) {
  const Icon = item.icon;
  return (
    <li>
      <Link
        href={item.href}
        aria-current={active ? "page" : undefined}
        title={collapsed ? (badge > 0 ? `${item.label} (${badge} unread)` : item.label) : undefined}
        className={cn(
          "relative flex min-h-10 items-center gap-3 rounded-control text-body transition-colors duration-150",
          collapsed ? "justify-center px-0" : "ps-3 pe-2.5",
          active ? "bg-sunken font-medium text-text" : "text-text-muted hover:bg-sunken hover:text-text"
        )}
      >
        {active && (
          <span
            aria-hidden="true"
            className="absolute inset-y-2 start-0 w-0.5 rounded-full bg-primary"
          />
        )}
        <Icon className="h-4 w-4 shrink-0" strokeWidth={1.75} aria-hidden="true" />
        {!collapsed && <span className="truncate">{item.label}</span>}
        {badge > 0 && !collapsed && (
          <span
            className="ms-auto rounded-full bg-sunken px-1.5 text-min tabular text-text-muted"
            aria-label={`${badge} unread`}
          >
            {badge > 99 ? "99+" : badge}
          </span>
        )}
        {badge > 0 && collapsed && (
          // The rail is 64px: a number would cover the icon, so a dot says
          // "something", and the count is in the title and for the reader.
          <span
            className="absolute top-2 end-2.5 h-2 w-2 rounded-full bg-attention"
            aria-label={`${badge} unread`}
          />
        )}
      </Link>
    </li>
  );
}

/**
 * Onboarding's frame: the mark, the name, and one way out. The sign-in
 * gate still stands in front of it; only the navigation is withheld.
 */
function OnboardingFrame({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-screen">
      <header className="flex h-14 items-center justify-between border-b border-border bg-surface px-4 md:px-8">
        <span className="flex items-center gap-2.5">
          <Mark />
          <span className="font-serif text-h3 font-semibold tracking-tight">MarketGrind</span>
        </span>
        <Link href="/overview" className="min-h-10 py-2 text-body text-text-muted hover:text-text">
          Save and finish later
        </Link>
      </header>
      <main id="main" className="px-4 py-6 md:px-8 md:py-8">
        <div className="mx-auto w-full max-w-[1120px]">{children}</div>
      </main>
    </div>
  );
}

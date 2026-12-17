"use client";

import { useMutation } from "@tanstack/react-query";
import { LogOut, Menu, PanelLeftClose, PanelLeftOpen, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, useSyncExternalStore } from "react";

import { ThemeToggle } from "@/components/theme-toggle";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { NAV, type NavItem } from "@/lib/nav";
import { usePageTitle } from "@/lib/page-title";
import {
  getSidebarCollapsed,
  getSidebarServerSnapshot,
  setSidebarCollapsed,
  subscribeSidebar,
} from "@/lib/sidebar";
import type { Me } from "@/lib/types";

/**
 * The application shell: one sidebar, and nothing above the page.
 *
 * The sidebar carries the brand, eight destinations, a smaller list of the
 * rest, and the reader at the bottom with the two controls that belong to
 * them. There is no header bar on a desktop: the page's own title is the
 * header, and a strip across the top that repeats the company name and
 * holds a sign-out button is chrome a reader pays for on every screen. On
 * a phone the top bar comes back, because it is where the menu lives.
 *
 * Collapsed state is remembered in localStorage, read through the external
 * store in `lib/sidebar` rather than copied into React state. It is a
 * per-viewer convenience and nothing depends on it surviving.
 *
 * Navigation items that are not ready are rendered as text rather than
 * links. Making them look clickable and then doing nothing is worse than
 * admitting they are not built.
 */
export function Shell({ me, children }: { me: Me | null; children: React.ReactNode }) {
  const pathname = usePathname();
  const collapsed = useSyncExternalStore(
    subscribeSidebar,
    getSidebarCollapsed,
    getSidebarServerSnapshot
  );
  const [mobileOpen, setMobileOpen] = useState(false);
  usePageTitle();

  // Escape closes the slide-out, as it closes every other overlay. The
  // listener exists only while the drawer is open, so a page with it shut
  // pays nothing and a page's own Escape handling is not pre-empted.
  useEffect(() => {
    if (!mobileOpen) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMobileOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [mobileOpen]);

  // Navigating closes the slide-out. This is the route changing, not an
  // external system to synchronise with, so React's documented pattern is to
  // adjust during render rather than to schedule an effect: the drawer is
  // never painted open on the page it has just left.
  const [shownFor, setShownFor] = useState(pathname);
  if (shownFor !== pathname) {
    setShownFor(pathname);
    setMobileOpen(false);
  }

  const [main, ...rest] = NAV;
  const who = me?.companyName ?? me?.fullName ?? "";
  const initial = who.trim().charAt(0).toUpperCase() || "M";

  return (
    <div className="flex min-h-screen">
      {/* -------------------------------------------------- mobile overlay */}
      {mobileOpen && (
        <button
          type="button"
          aria-label="Close navigation"
          className="fixed inset-0 z-30 bg-scrim lg:hidden"
          onClick={() => setMobileOpen(false)}
        />
      )}

      {/* ---------------------------------------------------------- sidebar */}
      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-40 flex flex-col border-r border-border bg-bg",
          "transition-[width,transform] duration-200 ease-out",
          collapsed ? "w-16" : "w-60",
          mobileOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"
        )}
      >
        <div className={cn("flex h-16 items-center", collapsed ? "justify-center" : "px-5")}>
          <Link href="/overview" className="flex items-center gap-2.5 overflow-hidden">
            <Mark />
            {!collapsed && (
              <span className="truncate font-serif text-h3 tracking-tight">MarketGrind</span>
            )}
          </Link>
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            className="ml-auto rounded-control p-1 text-text-subtle hover:text-text lg:hidden"
            aria-label="Close navigation"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <nav className="flex-1 overflow-y-auto px-3 pb-4" aria-label="Main">
          <NavList items={main.items} pathname={pathname} collapsed={collapsed} />
          {rest.map((group) => (
            <div key={group.label} className="mt-5 border-t border-border pt-4">
              {!collapsed && (
                <p className="px-2.5 pb-1.5 text-min font-medium tracking-[0.12em] text-text-subtle uppercase">
                  {group.label}
                </p>
              )}
              <NavList items={group.items} pathname={pathname} collapsed={collapsed} small />
            </div>
          ))}
        </nav>

        {/* ------------------------------------------------------- the reader */}
        <div className="border-t border-border p-3">
          {me && !collapsed && (
            <div className="mb-3 flex items-center gap-2.5 px-1">
              <span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-primary font-serif text-small text-on-primary">
                {initial}
              </span>
              <div className="min-w-0">
                <p className="truncate text-body font-medium">{who}</p>
                {me.business?.industryLabel && (
                  <p className="truncate text-min text-text-subtle">{me.business.industryLabel}</p>
                )}
              </div>
            </div>
          )}
          <div
            className={cn(
              "flex items-center gap-1",
              collapsed ? "flex-col" : "justify-between"
            )}
          >
            <ThemeToggle />
            <div className={cn("flex items-center", collapsed && "flex-col")}>
              <SignOutButton />
              <button
                type="button"
                onClick={() => setSidebarCollapsed(!collapsed)}
                className="hidden rounded-control p-1.5 text-text-subtle hover:bg-sunken hover:text-text lg:grid"
                aria-label={collapsed ? "Expand navigation" : "Collapse navigation"}
                title={collapsed ? "Expand" : "Collapse"}
              >
                {collapsed ? (
                  <PanelLeftOpen className="h-4 w-4" />
                ) : (
                  <PanelLeftClose className="h-4 w-4" />
                )}
              </button>
            </div>
          </div>
        </div>
      </aside>

      {/* ------------------------------------------------------------- main */}
      <div
        className={cn(
          "flex min-w-0 flex-1 flex-col transition-[padding] duration-200",
          collapsed ? "lg:pl-16" : "lg:pl-60"
        )}
      >
        <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-border bg-bg/90 px-4 backdrop-blur-sm lg:hidden">
          <button
            type="button"
            onClick={() => setMobileOpen(true)}
            className="rounded-control p-1 text-text-muted hover:text-text"
            aria-label="Open navigation"
            aria-expanded={mobileOpen}
          >
            <Menu className="h-5 w-5" />
          </button>
          <Link href="/overview" className="flex items-center gap-2">
            <Mark />
            <span className="font-serif text-body tracking-tight">MarketGrind</span>
          </Link>
        </header>

        <main id="main" className="flex-1 px-4 py-6 sm:px-6 lg:px-10 lg:py-9">
          <div className="mx-auto w-full max-w-[1180px]">{children}</div>
        </main>
      </div>
    </div>
  );
}

/** The mark: a serif M on a charcoal disc. The one place the brand is drawn. */
function Mark() {
  return (
    <span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-primary font-serif text-body leading-none text-on-primary">
      M
    </span>
  );
}

function NavList({
  items,
  pathname,
  collapsed,
  small = false,
}: {
  items: NavItem[];
  pathname: string;
  collapsed: boolean;
  small?: boolean;
}) {
  return (
    <ul className={small ? "space-y-0" : "space-y-0.5"}>
      {items.map((item) => {
        const Icon = item.icon;
        const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
        const row = cn(
          "flex items-center gap-3 rounded-control transition-colors",
          small ? "px-2.5 py-1 text-small" : "px-2.5 py-[7px] text-body",
          collapsed && "justify-center px-0"
        );

        if (!item.ready) {
          return (
            <li key={item.href}>
              <span className={cn(row, "cursor-default text-text-subtle/70")} title="Not built yet">
                <Icon className="h-4 w-4 shrink-0" />
                {!collapsed && (
                  <>
                    <span className="truncate">{item.label}</span>
                    <span className="ml-auto text-min text-text-subtle/60">soon</span>
                  </>
                )}
              </span>
            </li>
          );
        }

        return (
          <li key={item.href}>
            <Link
              href={item.href}
              aria-current={active ? "page" : undefined}
              title={collapsed ? item.label : undefined}
              className={cn(
                row,
                active
                  ? "bg-surface font-medium text-text "
                  : "text-text-muted hover:bg-sunken/70 hover:text-text"
              )}
            >
              <Icon
                className={cn("h-4 w-4 shrink-0", active ? "text-positive" : "text-text-subtle")}
              />
              {!collapsed && <span className="truncate">{item.label}</span>}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

/**
 * Sign out.
 *
 * A full page load rather than a router push: everything this tab holds —
 * the React Query cache, the cached CSRF token, the shell rendered around
 * the user who just left — belongs to the session that has ended, and a
 * browser starting fresh discards all of it at once.
 *
 * `onSettled` rather than `onSuccess`: somebody who clicked sign out should
 * end up signed out of this tab whether or not the request reached the
 * server. The sign-in page will tell them the truth either way.
 */
function SignOutButton() {
  const signOut = useMutation({
    mutationFn: api.signOut,
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- a full load is the point, not an oversight: see above.
    onSettled: () => window.location.assign("/login"),
  });

  return (
    <button
      type="button"
      onClick={() => signOut.mutate()}
      disabled={signOut.isPending}
      aria-label="Sign out"
      title="Sign out"
      className="grid rounded-control p-1.5 text-text-subtle transition-colors hover:bg-sunken hover:text-text disabled:opacity-50"
    >
      <LogOut className="h-4 w-4" />
    </button>
  );
}

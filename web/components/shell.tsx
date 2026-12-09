"use client";

import { useMutation } from "@tanstack/react-query";
import { Menu, PanelLeftClose, PanelLeftOpen, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, useSyncExternalStore } from "react";

import { ThemeToggle } from "@/components/theme-toggle";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { NAV } from "@/lib/nav";
import {
  getSidebarCollapsed,
  getSidebarServerSnapshot,
  setSidebarCollapsed,
  subscribeSidebar,
} from "@/lib/sidebar";
import type { Me } from "@/lib/types";

/**
 * The application shell: a persistent collapsible sidebar on desktop, a
 * slide-out on mobile.
 *
 * Collapsed state is remembered in localStorage, read through the external
 * store in `lib/sidebar` rather than copied into React state. It is a
 * per-viewer convenience and nothing depends on it surviving.
 *
 * Navigation items that are not ready are rendered as text rather than links.
 * Making them look clickable and then doing nothing is worse than admitting
 * they are not built.
 */
export function Shell({ me, children }: { me: Me | null; children: React.ReactNode }) {
  const pathname = usePathname();
  const collapsed = useSyncExternalStore(
    subscribeSidebar,
    getSidebarCollapsed,
    getSidebarServerSnapshot
  );
  const [mobileOpen, setMobileOpen] = useState(false);

  // Navigating closes the slide-out. This is the route changing, not an
  // external system to synchronise with, so React's documented pattern is to
  // adjust during render rather than to schedule an effect: the drawer is
  // never painted open on the page it has just left.
  const [shownFor, setShownFor] = useState(pathname);
  if (shownFor !== pathname) {
    setShownFor(pathname);
    setMobileOpen(false);
  }

  function toggleCollapsed() {
    setSidebarCollapsed(!collapsed);
  }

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
          "fixed inset-y-0 left-0 z-40 flex flex-col border-r border-line bg-paper",
          "transition-[width,transform] duration-200 ease-out",
          collapsed ? "w-[4.25rem]" : "w-64",
          mobileOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"
        )}
      >
        <div className="flex h-14 items-center gap-2 border-b border-line px-4">
          <Link href="/overview" className="flex items-center gap-2 overflow-hidden">
            <span className="grid h-7 w-7 shrink-0 place-items-center rounded-sm bg-charcoal text-2xs font-semibold tracking-tight text-ivory">
              MG
            </span>
            {!collapsed && (
              <span className="truncate text-sm font-semibold tracking-tight">
                MarketGrind
              </span>
            )}
          </Link>
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            className="ml-auto rounded-sm p-1 text-ink-subtle hover:text-ink lg:hidden"
            aria-label="Close navigation"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <nav className="flex-1 overflow-y-auto px-2 py-3" aria-label="Main">
          {NAV.map((group) => (
            <div key={group.label} className="mb-4">
              {!collapsed && (
                <p className="px-2 pb-1 text-2xs font-medium uppercase tracking-[0.08em] text-ink-subtle">
                  {group.label}
                </p>
              )}
              <ul className="space-y-0.5">
                {group.items.map((item) => {
                  const Icon = item.icon;
                  const active =
                    pathname === item.href || pathname.startsWith(`${item.href}/`);

                  if (!item.ready) {
                    return (
                      <li key={item.href}>
                        <span
                          className={cn(
                            "flex items-center gap-2.5 rounded-md px-2 py-1.5 text-sm",
                            "cursor-default text-ink-subtle/70"
                          )}
                          title="Not built yet"
                        >
                          <Icon className="h-4 w-4 shrink-0" />
                          {!collapsed && (
                            <>
                              <span className="truncate">{item.label}</span>
                              <span className="ml-auto text-2xs text-ink-subtle/60">
                                soon
                              </span>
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
                          "flex items-center gap-2.5 rounded-md px-2 py-1.5 text-sm transition-colors",
                          active
                            ? "bg-olive-soft font-medium text-olive-ink"
                            : "text-ink-muted hover:bg-ivory hover:text-ink"
                        )}
                      >
                        <Icon className="h-4 w-4 shrink-0" />
                        {!collapsed && <span className="truncate">{item.label}</span>}
                      </Link>
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </nav>

        <div className="border-t border-line p-2">
          <button
            type="button"
            onClick={toggleCollapsed}
            className="hidden w-full items-center gap-2.5 rounded-md px-2 py-1.5 text-sm text-ink-subtle hover:bg-ivory hover:text-ink lg:flex"
          >
            {collapsed ? (
              <PanelLeftOpen className="h-4 w-4" />
            ) : (
              <>
                <PanelLeftClose className="h-4 w-4" />
                <span>Collapse</span>
              </>
            )}
          </button>
        </div>
      </aside>

      {/* ------------------------------------------------------------- main */}
      <div
        className={cn(
          "flex min-w-0 flex-1 flex-col transition-[padding] duration-200",
          collapsed ? "lg:pl-[4.25rem]" : "lg:pl-64"
        )}
      >
        <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-line bg-ivory/90 px-4 backdrop-blur-sm sm:px-6">
          <button
            type="button"
            onClick={() => setMobileOpen(true)}
            className="rounded-sm p-1 text-ink-muted hover:text-ink lg:hidden"
            aria-label="Open navigation"
          >
            <Menu className="h-5 w-5" />
          </button>

          <div className="ml-auto flex items-center gap-3 text-sm">
            {me?.business?.industryLabel && (
              <span className="hidden text-ink-subtle sm:inline">
                {me.business.industryLabel}
              </span>
            )}
            {me && (
              <span className="hidden text-ink-muted sm:inline">
                {me.companyName ?? me.fullName}
              </span>
            )}
            <ThemeToggle />
            <SignOutButton />
          </div>
        </header>

        <main className="flex-1 px-4 py-6 sm:px-6 lg:px-8">
          <div className="mx-auto w-full max-w-[1400px]">{children}</div>
        </main>
      </div>
    </div>
  );
}

/**
 * Sign out.
 *
 * A request rather than the form post this used to be, because the Jinja
 * route it posted to is going away. The session row is deleted either way.
 *
 * What changed is the cleanup. A full page load rather than a router push:
 * everything this tab holds — the React Query cache, the cached CSRF token,
 * the shell rendered around the user who just left — belongs to the session
 * that has ended, and a browser starting fresh discards all of it at once. A
 * client-side route change would leave that cache to be cleared by hand, and
 * a `back` could paint the previous user's feed out of it.
 *
 * `onSettled` rather than `onSuccess`: somebody who clicked sign out should
 * end up signed out of this tab whether or not the request reached the
 * server. Leaving them on a page they believe they have left is the worse
 * failure, and the sign-in page will tell them the truth either way.
 */
function SignOutButton() {
  const signOut = useMutation({
    mutationFn: api.signOut,
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- a full load is the point, not an oversight: see above.
    onSettled: () => window.location.assign("/login"),
  });

  return (
    <button
      onClick={() => signOut.mutate()}
      disabled={signOut.isPending}
      className="text-ink-subtle transition-colors hover:text-ink disabled:opacity-50"
    >
      Sign out
    </button>
  );
}

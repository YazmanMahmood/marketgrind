"use client";

import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { cn } from "@/lib/cn";
import { MOBILE_MORE_ICON, MOBILE_MORE_ITEMS, MOBILE_TABS } from "@/lib/nav";

function isActive(pathname: string, href: string): boolean {
  return pathname === href || pathname.startsWith(`${href}/`);
}

/** The short name a 72px-wide tab can carry. */
const SHORT: Record<string, string> = { "Costs & prices": "Costs" };

/**
 * The phone's bottom bar: Today, Feed, Competitors, Costs, and More.
 *
 * Five targets a thumb can reach, each at least 48px tall, padded for the
 * home indicator with the safe-area inset. More opens a sheet with the
 * two remaining destinations and settings, so nothing is more than two
 * taps away and nothing hides behind a hamburger.
 */
export function MobileTabBar({ pathname, unread }: { pathname: string; unread: number }) {
  const [moreOpen, setMoreOpen] = useState(false);
  const moreActive = MOBILE_MORE_ITEMS.some((item) => isActive(pathname, item.href));
  const MoreIcon = MOBILE_MORE_ICON;

  return (
    <nav
      aria-label="Main"
      className="fixed inset-x-0 bottom-0 z-30 border-t border-border bg-surface md:hidden"
      style={{ paddingBottom: "env(safe-area-inset-bottom, 0px)" }}
    >
      <ul className="grid grid-cols-5">
        {MOBILE_TABS.map((item) => {
          const active = isActive(pathname, item.href);
          return (
            <li key={item.href}>
              <Link
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "relative flex min-h-12 flex-col items-center justify-center gap-0.5 px-1 text-min font-medium",
                  active ? "text-text" : "text-text-muted"
                )}
              >
                <item.icon className="h-5 w-5" strokeWidth={1.75} aria-hidden="true" />
                <span>{SHORT[item.label] ?? item.label}</span>
                {item.badge === "unread" && unread > 0 && (
                  <span
                    aria-label={`${unread} unread`}
                    className="absolute top-1 end-[calc(50%-1.5rem)] rounded-full bg-sunken px-1.5 text-min tabular text-text-muted"
                  >
                    {unread > 99 ? "99+" : unread}
                  </span>
                )}
              </Link>
            </li>
          );
        })}
        <li>
          <Dialog.Root open={moreOpen} onOpenChange={setMoreOpen}>
            <Dialog.Trigger asChild>
              <button
                type="button"
                aria-current={moreActive ? "page" : undefined}
                className={cn(
                  "flex min-h-12 w-full flex-col items-center justify-center gap-0.5 px-1 text-min font-medium",
                  moreActive ? "text-text" : "text-text-muted"
                )}
              >
                <MoreIcon className="h-5 w-5" strokeWidth={1.75} aria-hidden="true" />
                <span>More</span>
              </button>
            </Dialog.Trigger>
            <Dialog.Portal>
              <Dialog.Overlay className="fixed inset-0 z-40 bg-scrim" />
              <Dialog.Content
                className="fixed inset-x-0 bottom-0 z-50 rounded-t-card border-t border-border bg-surface p-4 shadow-float"
                style={{ paddingBottom: "calc(env(safe-area-inset-bottom, 0px) + 1rem)" }}
              >
                <div className="flex items-center justify-between">
                  <Dialog.Title className="text-h3 font-semibold">More</Dialog.Title>
                  <Dialog.Close
                    aria-label="Close"
                    className="grid h-10 w-10 place-items-center rounded-control text-text-muted hover:bg-sunken"
                  >
                    <X className="h-4 w-4" aria-hidden="true" />
                  </Dialog.Close>
                </div>
                <Dialog.Description className="sr-only">
                  The rest of the application.
                </Dialog.Description>
                <ul className="mt-2 divide-y divide-border">
                  {MOBILE_MORE_ITEMS.map((item) => (
                    <li key={item.href}>
                      <Link
                        href={item.href}
                        onClick={() => setMoreOpen(false)}
                        aria-current={isActive(pathname, item.href) ? "page" : undefined}
                        className="flex min-h-12 items-center text-body font-medium text-text"
                      >
                        {item.label}
                      </Link>
                    </li>
                  ))}
                </ul>
              </Dialog.Content>
            </Dialog.Portal>
          </Dialog.Root>
        </li>
      </ul>
    </nav>
  );
}

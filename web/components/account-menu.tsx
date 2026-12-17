"use client";

import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import { useMutation } from "@tanstack/react-query";
import { ChevronsUpDown, LogOut } from "lucide-react";
import Link from "next/link";

import { MENU_ITEM, ThemeItems } from "@/components/theme-toggle";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { ACCOUNT_MENU } from "@/lib/nav";
import type { Me } from "@/lib/types";

/**
 * The account menu: the business's name, and under it the three settings
 * pages, the theme, and sign out.
 *
 * One menu for both the sidebar foot and the phone's top bar, so the
 * things that belong to the reader are always in the same place. Radix
 * gives the keyboard handling and the escape-to-close; the theme is a
 * radio group inside it, which is where the brief put it.
 */
export function AccountMenu({ me, compact = false }: { me: Me | null; compact?: boolean }) {
  const who = me?.companyName ?? me?.fullName ?? "Your account";
  const initial = who.trim().charAt(0).toUpperCase() || "M";

  const signOut = useMutation({
    mutationFn: api.signOut,
    // A full load, not a router push: everything this tab holds belongs to
    // the session that has just ended.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- a full load is the point, not an oversight: see above.
    onSettled: () => window.location.assign("/login"),
  });

  return (
    <DropdownMenu.Root modal={false}>
      <DropdownMenu.Trigger asChild>
        <button
          type="button"
          aria-label={compact ? `Account: ${who}` : undefined}
          className={cn(
            "flex min-h-10 items-center gap-2.5 rounded-control text-start transition-colors duration-150 hover:bg-sunken",
            compact ? "p-1" : "w-full px-2 py-1.5"
          )}
        >
          <span
            aria-hidden="true"
            className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-primary text-small font-semibold text-on-primary"
          >
            {initial}
          </span>
          {!compact && (
            <>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-body font-medium">{who}</span>
                {me?.business?.industryLabel && (
                  <span className="block truncate text-min text-text-subtle">
                    {me.business.industryLabel}
                  </span>
                )}
              </span>
              <ChevronsUpDown className="h-4 w-4 shrink-0 text-text-muted" aria-hidden="true" />
            </>
          )}
        </button>
      </DropdownMenu.Trigger>

      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align={compact ? "end" : "start"}
          side={compact ? "bottom" : "top"}
          sideOffset={6}
          className="z-50 min-w-56 rounded-card border border-border bg-surface p-1 shadow-float"
        >
          {ACCOUNT_MENU.map((item) => (
            <DropdownMenu.Item key={item.href} asChild>
              <Link href={item.href} className={MENU_ITEM}>
                <item.icon className="h-4 w-4 text-text-muted" strokeWidth={1.75} aria-hidden="true" />
                {item.label}
              </Link>
            </DropdownMenu.Item>
          ))}

          <DropdownMenu.Separator className="my-1 h-px bg-border" />
          <DropdownMenu.Label className="px-2.5 pt-1 pb-0.5 text-overline font-semibold tracking-[0.06em] text-text-subtle uppercase">
            Theme
          </DropdownMenu.Label>
          <ThemeItems />

          <DropdownMenu.Separator className="my-1 h-px bg-border" />
          <DropdownMenu.Item
            onSelect={() => signOut.mutate()}
            disabled={signOut.isPending}
            className={MENU_ITEM}
          >
            <LogOut className="h-4 w-4 text-text-muted" strokeWidth={1.75} aria-hidden="true" />
            Sign out
          </DropdownMenu.Item>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}

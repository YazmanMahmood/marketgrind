"use client";

import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import { Check, Monitor, Moon, Sun } from "lucide-react";
import { useSyncExternalStore } from "react";

import { cn } from "@/lib/cn";
import {
  getServerPreference,
  getThemePreference,
  setThemePreference,
  subscribeTheme,
  type ThemePreference,
} from "@/lib/theme";

const THEMES: Array<{ value: ThemePreference; label: string; icon: typeof Sun }> = [
  { value: "light", label: "Light", icon: Sun },
  { value: "dark", label: "Dark", icon: Moon },
  { value: "system", label: "Follow system", icon: Monitor },
];

export const MENU_ITEM =
  "flex min-h-10 cursor-pointer items-center gap-2.5 rounded-control px-2.5 text-body text-text outline-none data-[highlighted]:bg-sunken data-[disabled]:opacity-50";

/**
 * The three theme choices as radio items inside a menu.
 *
 * Both menus that offer the theme -- the account menu in the shell and
 * the small one in the public header -- render these, so the choice is
 * made in one place and looks the same in both.
 */
export function ThemeItems() {
  const preference = useSyncExternalStore(subscribeTheme, getThemePreference, getServerPreference);
  return (
    <DropdownMenu.RadioGroup
      value={preference}
      onValueChange={(value) => setThemePreference(value as ThemePreference)}
    >
      {THEMES.map((theme) => (
        <DropdownMenu.RadioItem key={theme.value} value={theme.value} className={MENU_ITEM}>
          <theme.icon className="h-4 w-4 text-text-muted" strokeWidth={1.75} aria-hidden="true" />
          <span className="flex-1">{theme.label}</span>
          <DropdownMenu.ItemIndicator>
            <Check className="h-4 w-4" aria-hidden="true" />
          </DropdownMenu.ItemIndicator>
        </DropdownMenu.RadioItem>
      ))}
    </DropdownMenu.RadioGroup>
  );
}

/**
 * The theme on its own, for the public header where there is no account
 * to hang it on: one icon button that opens the three choices.
 */
export function ThemeToggle({ className }: { className?: string }) {
  const preference = useSyncExternalStore(subscribeTheme, getThemePreference, getServerPreference);
  const Icon = THEMES.find((theme) => theme.value === preference)?.icon ?? Monitor;
  return (
    <DropdownMenu.Root modal={false}>
      <DropdownMenu.Trigger asChild>
        <button
          type="button"
          aria-label="Theme"
          className={cn(
            "grid h-10 w-10 place-items-center rounded-control text-text-muted transition-colors duration-150 hover:bg-sunken hover:text-text",
            className
          )}
        >
          <Icon className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
        </button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="end"
          sideOffset={6}
          className="z-50 min-w-44 rounded-card border border-border bg-surface p-1 shadow-float"
        >
          <ThemeItems />
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}

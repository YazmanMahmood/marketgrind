"use client";

import { Monitor, Moon, Sun } from "lucide-react";
import { useSyncExternalStore } from "react";

import { cn } from "@/lib/cn";
import {
  getServerPreference,
  getThemePreference,
  setThemePreference,
  subscribeTheme,
  type ThemePreference,
} from "@/lib/theme";

const CHOICES: Array<{ value: ThemePreference; label: string; icon: typeof Sun }> = [
  { value: "light", label: "Light", icon: Sun },
  { value: "system", label: "Follow system", icon: Monitor },
  { value: "dark", label: "Dark", icon: Moon },
];

/**
 * Light, dark, or whatever the device says.
 *
 * Three buttons in a row rather than one that cycles: a reader should be
 * able to see which is chosen and pick another in one click, and a toggle
 * that cycles through three states hides two of them. It is a radio group
 * to a screen reader, which is what it is.
 *
 * The server does not know the preference, so it renders "system" and the
 * client corrects it on hydration. The inline script in the root layout has
 * already applied the right colours by then, so the only thing that moves
 * is which of the three is underlined.
 */
export function ThemeToggle({ className }: { className?: string }) {
  const preference = useSyncExternalStore(
    subscribeTheme,
    getThemePreference,
    getServerPreference
  );

  return (
    <div
      role="radiogroup"
      aria-label="Appearance"
      className={cn(
        "inline-flex items-center rounded-control border border-border bg-surface p-0.5",
        className
      )}
    >
      {CHOICES.map(({ value, label, icon: Icon }) => {
        const selected = preference === value;
        return (
          <button
            key={value}
            type="button"
            role="radio"
            aria-checked={selected}
            aria-label={label}
            title={label}
            onClick={() => setThemePreference(value)}
            className={cn(
              "grid h-6 w-7 place-items-center rounded-control transition-colors",
              selected
                ? "bg-bg text-text"
                : "text-text-subtle hover:text-text"
            )}
          >
            <Icon className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        );
      })}
    </div>
  );
}

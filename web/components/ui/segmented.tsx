"use client";

import { cn } from "@/lib/cn";

/**
 * A short row of mutually exclusive choices: a period, an order, a range.
 *
 * Buttons rather than a select, because every choice is visible and one
 * press away, and there are never more than five. A radio group to a
 * screen reader. Each segment is 28px tall inside its frame, 36px under
 * a finger.
 */
export function Segmented<T extends string | number>({
  options,
  value,
  onChange,
  label,
  size = "sm",
  className,
}: {
  options: Array<{ value: T; label: string }>;
  value: T;
  onChange: (value: T) => void;
  label: string;
  size?: "sm" | "xs";
  className?: string;
}) {
  return (
    <div
      role="radiogroup"
      aria-label={label}
      className={cn("inline-flex max-w-full items-center overflow-x-auto rounded-control border border-border bg-surface p-0.5", className)}
    >
      {options.map((option) => {
        const selected = option.value === value;
        return (
          <button
            key={String(option.value)}
            type="button"
            role="radio"
            aria-checked={selected}
            onClick={() => onChange(option.value)}
            className={cn(
              "rounded-control px-2.5 font-medium whitespace-nowrap transition-colors duration-150 pointer-coarse:min-h-9",
              size === "sm" ? "min-h-7 text-small" : "min-h-6 text-min",
              selected ? "bg-primary text-on-primary" : "text-text-muted hover:text-text"
            )}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}

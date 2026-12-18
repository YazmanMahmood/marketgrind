"use client";

import { Loader2 } from "lucide-react";

import { cn } from "@/lib/cn";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "destructive";

/**
 * The button.
 *
 * Four variants, each named for what it does and never for a colour:
 * primary is the one thing to do on the page, secondary is everything
 * else, ghost sits inside a row, destructive ends something. 36px tall,
 * 40px where the pointer is a finger. `loading` shows a spinner in place
 * of the label and keeps the width, so the row does not jump while a
 * save is in flight, and the button cannot be pressed twice.
 */
export function Button({
  variant = "secondary",
  size = "md",
  loading = false,
  className,
  children,
  disabled,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: ButtonVariant;
  size?: "md" | "sm";
  loading?: boolean;
}) {
  return (
    <button
      {...props}
      // Loading does not disable: a disabled button drops keyboard focus to
      // the page, and the reader who pressed Save would find their next
      // Enter going nowhere. It announces busy, refuses the click, and
      // keeps the focus where it was.
      disabled={disabled}
      aria-disabled={disabled || loading || undefined}
      aria-busy={loading || undefined}
      onClick={(event) => {
        if (loading) {
          event.preventDefault();
          return;
        }
        props.onClick?.(event);
      }}
      className={cn(
        "relative inline-flex items-center justify-center gap-1.5 rounded-control font-medium whitespace-nowrap",
        "transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-50 aria-disabled:cursor-progress",
        size === "md" ? "h-9 px-3 text-body pointer-coarse:h-10" : "h-8 px-2.5 text-small pointer-coarse:h-10",
        variant === "primary" && "bg-primary text-on-primary hover:bg-primary/90",
        variant === "secondary" && "border border-border bg-surface text-text hover:bg-sunken",
        variant === "ghost" && "text-text-muted hover:bg-sunken hover:text-text",
        variant === "destructive" && "bg-negative-soft text-negative-text hover:bg-negative/20",
        className
      )}
    >
      <span className={cn("inline-flex items-center gap-1.5", loading && "invisible")}>{children}</span>
      {loading && (
        <span className="absolute inset-0 grid place-items-center">
          <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.75} aria-hidden="true" />
          <span className="sr-only">Working</span>
        </span>
      )}
    </button>
  );
}

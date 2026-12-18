"use client";

import * as RadixTooltip from "@radix-ui/react-tooltip";
import { Info } from "lucide-react";

import { cn } from "@/lib/cn";

/**
 * "How we know this", behind a small mark.
 *
 * The explanations used to sit under every heading as a paragraph, and
 * twelve of them on a page made twelve paragraphs before a figure. Each
 * is now a tooltip: there for the reader who wants it, out of the way of
 * the one who does not. Opens on hover and on focus; the text is also in
 * the trigger for a screen reader, so nothing depends on hovering.
 *
 * With `children` the tooltip wraps that element; without, it draws its
 * own 16px info mark on a 40px target.
 */
export function Tooltip({
  content,
  label = "How we know this",
  children,
  className,
}: {
  content: React.ReactNode;
  /** The accessible name of the mark, when the tooltip draws its own. */
  label?: string;
  children?: React.ReactElement;
  className?: string;
}) {
  return (
    <RadixTooltip.Provider delayDuration={150} skipDelayDuration={400}>
    <RadixTooltip.Root>
      <RadixTooltip.Trigger asChild>
        {children ?? (
          <button
            type="button"
            className={cn(
              "-m-3 grid h-10 w-10 shrink-0 place-items-center rounded-control text-text-subtle hover:text-text-muted",
              className
            )}
          >
            <Info className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
            <span className="sr-only">
              {label}. {typeof content === "string" ? content : null}
            </span>
          </button>
        )}
      </RadixTooltip.Trigger>
      <RadixTooltip.Portal>
        <RadixTooltip.Content
          side="top"
          sideOffset={6}
          collisionPadding={12}
          className="z-50 max-w-xs rounded-card border border-border bg-surface px-3 py-2 text-small text-text shadow-float"
        >
          {content}
        </RadixTooltip.Content>
      </RadixTooltip.Portal>
    </RadixTooltip.Root>
    </RadixTooltip.Provider>
  );
}

export { Provider as TooltipProvider } from "@radix-ui/react-tooltip";

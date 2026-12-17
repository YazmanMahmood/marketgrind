"use client";

import * as Tabs from "@radix-ui/react-tabs";
import { useRouter } from "next/navigation";

import { cn } from "@/lib/cn";
import type { Section } from "@/lib/nav";

/**
 * The tabs inside a section: Competitors, Costs & prices, Market, Settings.
 *
 * Each tab is a route, so the shell binds Radix's value to the current
 * path and a change is a navigation. Radix gives the arrow keys, the
 * roving focus and the `tablist` semantics; the underline is ours. The
 * active tab is `text` with a 2px `primary` line; the rest are
 * `text-muted`.
 */
export function SectionTabs({
  section,
  current,
  className,
}: {
  section: Section;
  current: string;
  className?: string;
}) {
  const router = useRouter();
  return (
    <Tabs.Root
      value={current}
      onValueChange={(href) => {
        if (href !== current) router.push(href);
      }}
      className={cn("border-b border-border", className)}
    >
      <Tabs.List
        aria-label={`${section.label} sections`}
        className="-mb-px flex gap-1 overflow-x-auto"
      >
        {section.tabs.map((tab) => (
          <Tabs.Trigger
            key={tab.href}
            value={tab.href}
            className={cn(
              "relative min-h-10 whitespace-nowrap px-3 text-body font-medium transition-colors duration-150",
              "border-b-2 border-transparent text-text-muted hover:text-text",
              "data-[state=active]:border-primary data-[state=active]:text-text"
            )}
          >
            {tab.label}
          </Tabs.Trigger>
        ))}
      </Tabs.List>
    </Tabs.Root>
  );
}

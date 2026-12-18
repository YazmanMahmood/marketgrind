"use client";

import * as Tabs from "@radix-ui/react-tabs";
import { useRouter } from "next/navigation";

import { TAB_LIST, TAB_TRIGGER } from "@/components/ui/tabs";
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
      <Tabs.List aria-label={`${section.label} sections`} className={TAB_LIST}>
        {section.tabs.map((tab) => (
          // No panel follows these tabs: each one is a route, and the page
          // itself is the panel. Radix would point aria-controls at a
          // content id that does not exist, which an audit rightly flags.
          <Tabs.Trigger key={tab.href} value={tab.href} className={TAB_TRIGGER} aria-controls={undefined}>
            {tab.label}
          </Tabs.Trigger>
        ))}
      </Tabs.List>
    </Tabs.Root>
  );
}

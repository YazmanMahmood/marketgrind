"use client";

import * as RadixTabs from "@radix-ui/react-tabs";

import { cn } from "@/lib/cn";

export const TAB_LIST = "-mb-px flex gap-1 overflow-x-auto";
export const TAB_TRIGGER = cn(
  "relative min-h-10 whitespace-nowrap px-3 text-body font-medium transition-colors duration-150",
  "border-b-2 border-transparent text-text-muted hover:text-text",
  "data-[state=active]:border-primary data-[state=active]:text-text"
);

/**
 * Underline tabs for choices inside a page. The section tabs in the shell
 * draw the same line with the same classes; this is the in-page version,
 * with panels. Radix gives the arrow keys and the roles.
 */
export function Tabs({
  items,
  value,
  onChange,
  label,
  className,
  children,
}: {
  items: Array<{ value: string; label: string }>;
  value: string;
  onChange: (value: string) => void;
  label: string;
  className?: string;
  children?: React.ReactNode;
}) {
  return (
    <RadixTabs.Root value={value} onValueChange={onChange} className={className}>
      <RadixTabs.List aria-label={label} className={cn(TAB_LIST, "border-b border-border")}>
        {items.map((item) => (
          <RadixTabs.Trigger key={item.value} value={item.value} className={TAB_TRIGGER}>
            {item.label}
          </RadixTabs.Trigger>
        ))}
      </RadixTabs.List>
      {children}
    </RadixTabs.Root>
  );
}

export function TabPanel({ value, children, className }: { value: string; children: React.ReactNode; className?: string }) {
  return (
    <RadixTabs.Content value={value} className={cn("pt-4 outline-none", className)}>
      {children}
    </RadixTabs.Content>
  );
}

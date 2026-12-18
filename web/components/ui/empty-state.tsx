import { Inbox, type LucideIcon } from "lucide-react";

import { cn } from "@/lib/cn";

/**
 * Nothing here, said once.
 *
 * One icon, one sentence, one action, and one per page: a page with four
 * empty sections shows one empty state for the page, not four. The
 * sentence says what would fill it; the action is how.
 */
export function EmptyState({
  icon: Icon = Inbox,
  title,
  description,
  action,
  className,
}: {
  icon?: LucideIcon;
  title: string;
  /** A second line, when the sentence needs one. Rare. */
  description?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex flex-col items-center rounded-card border border-dashed border-border bg-surface px-6 py-10 text-center",
        className
      )}
    >
      <Icon className="h-6 w-6 text-text-subtle" strokeWidth={1.5} aria-hidden="true" />
      <p className="mt-3 max-w-prose text-body font-medium text-text">{title}</p>
      {description && <p className="mx-auto mt-1 max-w-prose text-small text-text-subtle">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

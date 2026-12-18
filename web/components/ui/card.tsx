import { Tooltip } from "@/components/ui/tooltip";
import { cn } from "@/lib/cn";

/**
 * The card: surface, one hairline, 8px corners, no shadow. A shadow is for
 * something floating over the page; a card is part of it.
 */
export function Card({
  className,
  children,
  id,
}: {
  className?: string;
  children: React.ReactNode;
  /** An anchor a link can reach: `/settings#costs` lands on the cost card. */
  id?: string;
}) {
  return (
    <section
      id={id}
      className={cn("rounded-card border border-border bg-surface", id && "scroll-mt-20", className)}
    >
      {children}
    </section>
  );
}

export function CardHeader({
  title,
  hint,
  help,
  action,
}: {
  title: string;
  /** A fact about the card: a count, a period. Shown under the title. */
  hint?: React.ReactNode;
  /** A sentence about how to read the card, behind a small mark. */
  help?: string;
  action?: React.ReactNode;
}) {
  return (
    <header className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b border-border px-5 py-3">
      <div className="flex min-w-0 items-center gap-1.5">
        <div className="min-w-0">
          <h2 className="truncate text-body font-semibold tracking-tight">{title}</h2>
          {hint && <p className="mt-0.5 text-small text-text-subtle">{hint}</p>}
        </div>
        {help && <Tooltip content={help} label={`About ${title.toLowerCase()}`} />}
      </div>
      {action && <div className="min-w-0 max-w-full">{action}</div>}
    </header>
  );
}

export function CardBody({ className, children }: { className?: string; children: React.ReactNode }) {
  return <div className={cn("px-5 py-3", className)}>{children}</div>;
}

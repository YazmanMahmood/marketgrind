import { cn } from "@/lib/cn";

/** One grey bar. The shaped loaders below are built from it. */
export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-control bg-border/60", className)} aria-hidden="true" />;
}

function Busy({ label, className, children }: { label: string; className?: string; children: React.ReactNode }) {
  return (
    <div role="status" aria-busy="true" aria-label={label} className={className}>
      {children}
    </div>
  );
}

/**
 * Loaders shaped like what is coming.
 *
 * A page that will show rows shows row-shaped grey while it waits, in the
 * place the rows will take, so nothing moves when they arrive. No
 * spinners for a page load: a spinner says "wait" and a shape says what
 * for.
 */
export function SkeletonRows({ rows = 5, className }: { rows?: number; className?: string }) {
  return (
    <Busy label="Loading" className={cn("divide-y divide-border", className)}>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="flex items-start gap-3 py-3">
          <Skeleton className="mt-[7px] h-1.5 w-1.5 rounded-full" />
          <div className="flex-1 space-y-2">
            <Skeleton className="h-4 w-3/4" />
            <Skeleton className="h-3.5 w-1/2" />
            <Skeleton className="h-3 w-1/3" />
          </div>
        </div>
      ))}
    </Busy>
  );
}

export function SkeletonCard({ lines = 3, className }: { lines?: number; className?: string }) {
  return (
    <Busy label="Loading" className={cn("rounded-card border border-border bg-surface", className)}>
      <div className="border-b border-border px-5 py-3">
        <Skeleton className="h-4 w-40" />
      </div>
      <div className="space-y-2.5 px-5 py-4">
        {Array.from({ length: lines }, (_, i) => (
          <Skeleton key={i} className={cn("h-3.5", i % 3 === 2 ? "w-1/2" : "w-full")} />
        ))}
      </div>
    </Busy>
  );
}

export function SkeletonKpis({ count = 4, className }: { count?: number; className?: string }) {
  return (
    <Busy
      label="Loading"
      className={cn("grid grid-cols-2 divide-y divide-border rounded-card border border-border bg-surface md:grid-cols-4 md:divide-x md:divide-y-0", className)}
    >
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="space-y-2 px-5 py-4">
          <Skeleton className="h-3 w-24" />
          <Skeleton className="h-7 w-16" />
          <Skeleton className="h-3 w-28" />
        </div>
      ))}
    </Busy>
  );
}

export function SkeletonTable({ rows = 6, cols = 4, className }: { rows?: number; cols?: number; className?: string }) {
  return (
    <Busy label="Loading" className={cn("overflow-hidden rounded-card border border-border bg-surface", className)}>
      <div className="grid gap-x-4 border-b border-border px-5 py-3" style={{ gridTemplateColumns: `repeat(${cols}, 1fr)` }}>
        {Array.from({ length: cols }, (_, i) => (
          <Skeleton key={i} className="h-3 w-2/3" />
        ))}
      </div>
      {Array.from({ length: rows }, (_, r) => (
        <div
          key={r}
          className="grid gap-x-4 border-b border-border px-5 py-3 last:border-b-0"
          style={{ gridTemplateColumns: `repeat(${cols}, 1fr)` }}
        >
          {Array.from({ length: cols }, (_, c) => (
            <Skeleton key={c} className={cn("h-3.5", c === 0 ? "w-full" : "w-1/2")} />
          ))}
        </div>
      ))}
    </Busy>
  );
}

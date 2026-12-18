import Link from "next/link";

import { cn } from "@/lib/cn";

export type KpiTone = "neutral" | "negative" | "positive" | "attention";

const TONE: Record<KpiTone, string> = {
  neutral: "text-text",
  negative: "text-negative-text",
  positive: "text-positive-text",
  attention: "text-attention-text",
};

/** A value that is really no value: nothing, blank, or a dash of any kind. */
export function isMissing(value: React.ReactNode): boolean {
  if (value === null || value === undefined || value === false) return true;
  if (typeof value === "string") return /^\s*(?:[-\u2013\u2014]+)?\s*$/.test(value);
  return false;
}

/**
 * One figure with its label.
 *
 * Overline, a tabular number, one line of caption. When there is no
 * figure the caption carries the tile on its own, in `attention-text`,
 * and says what would produce one ("Add your costs to see this"). A
 * dash in a tile tells the reader nothing about what to do; a sentence
 * does.
 */
export function Kpi({
  label,
  value,
  caption,
  tone = "neutral",
  href,
  flush = false,
  className,
  trend,
}: {
  label: string;
  value?: React.ReactNode;
  caption?: React.ReactNode;
  tone?: KpiTone;
  href?: string;
  /** A sparkline and an arrow under the figure, drawn by the caller. */
  trend?: React.ReactNode;
  /** No frame of its own: for a row of tiles inside one card. */
  flush?: boolean;
  className?: string;
}) {
  const missing = isMissing(value);
  const body = (
    <>
      <p className="text-overline font-semibold tracking-[0.06em] text-text-subtle uppercase">{label}</p>
      {missing ? (
        <p className="mt-2 text-body text-attention-text">{caption ?? "Nothing to show yet"}</p>
      ) : (
        <>
          <p className={cn("tabular mt-2 text-kpi font-semibold", TONE[tone])}>{value}</p>
          {caption && <p className="mt-1 line-clamp-1 text-small text-text-subtle">{caption}</p>}
          {trend && <div className="mt-1">{trend}</div>}
        </>
      )}
    </>
  );
  const frame = cn(
    "block px-5 py-4",
    !flush && "rounded-card border border-border bg-surface",
    className
  );

  if (href) {
    return (
      <Link
        href={href}
        className={cn(frame, "transition-colors duration-150", flush ? "hover:bg-sunken" : "hover:border-border-control")}
      >
        {body}
      </Link>
    );
  }
  return <div className={frame}>{body}</div>;
}

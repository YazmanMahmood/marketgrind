import Link from "next/link";

import { cn } from "@/lib/cn";

export type RowTone = "urgent" | "favourable" | "normal";

const DOT: Record<RowTone, string> = {
  urgent: "bg-negative",
  favourable: "bg-positive",
  normal: "bg-chart-neutral",
};

/**
 * One item in a list of developments: a feed entry, an alert, a change.
 *
 * The whole row is the link. A dot says what kind of thing this is
 * (urgent, in the reader's favour, or neither), the headline says what
 * happened, one line in `text-muted` says why it matters to this reader,
 * and the metadata underneath says where it came from. Whatever belongs
 * at the end -- a cost range, a date -- goes in `aside`.
 */
export function ListRow({
  href,
  tone = "normal",
  title,
  why,
  meta,
  aside,
  className,
  rowId,
}: {
  href: string;
  tone?: RowTone;
  title: string;
  why?: React.ReactNode;
  /** Topic · source · time, joined here so every row joins them the same way. */
  meta?: Array<string | null | undefined> | React.ReactNode;
  aside?: React.ReactNode;
  className?: string;
  /** Marks the row for keyboard navigation (`j`/`k` in the feed). */
  rowId?: string | number;
}) {
  const metaLine = Array.isArray(meta)
    ? meta.filter((part): part is string => Boolean(part)).join(" · ")
    : meta;
  return (
    <Link
      href={href}
      data-row-id={rowId}
      className={cn(
        "group -mx-3 flex items-start gap-3 rounded-control px-3 py-3 transition-colors duration-150 hover:bg-sunken",
        className
      )}
    >
      <span aria-hidden="true" className={cn("mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full", DOT[tone])} />
      <span className="min-w-0 flex-1">
        <span className="block text-h3 font-semibold text-text">{title}</span>
        {why && <span className="mt-0.5 line-clamp-1 block text-body text-text-muted">{why}</span>}
        {metaLine && <span className="mt-1 block text-small text-text-subtle">{metaLine}</span>}
      </span>
      {aside && <span className="shrink-0 text-end">{aside}</span>}
    </Link>
  );
}

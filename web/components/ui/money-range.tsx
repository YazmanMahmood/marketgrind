import { cn } from "@/lib/cn";
import { money, range } from "@/lib/format";

/**
 * "Rs 6,200 – 9,600 / month".
 *
 * Both ends, always. The width of the band is the uncertainty the
 * backend went to some trouble to keep, and this is the last place it
 * could be thrown away. The two ends are the same only when the estimate
 * is exact, and then the figure is written once rather than twice.
 * With either end missing there is nothing honest to print, and the
 * caller says so in words (see Kpi).
 */
export function MoneyRange({
  low,
  high,
  currency,
  per,
  tone = "neutral",
  className,
}: {
  low: number | null | undefined;
  high: number | null | undefined;
  currency?: string | null;
  /** "month", "year": the unit the figure is per. */
  per?: string;
  tone?: "neutral" | "negative" | "positive";
  className?: string;
}) {
  if (low === null || low === undefined || high === null || high === undefined) return null;
  const text =
    low === high ? money(Math.abs(low), currency) : range(low, high, (v) => money(v, currency));
  return (
    <span
      className={cn(
        "tabular whitespace-nowrap",
        tone === "negative" && "text-negative-text",
        tone === "positive" && "text-positive-text",
        className
      )}
    >
      {text}
      {per && <span className="text-text-subtle"> / {per}</span>}
    </span>
  );
}

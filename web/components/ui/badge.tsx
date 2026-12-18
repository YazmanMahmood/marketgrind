import { cn } from "@/lib/cn";

export type BadgeTone = "neutral" | "negative" | "positive" | "attention";

const TONE: Record<BadgeTone, string> = {
  neutral: "bg-bg text-text-muted border-border",
  negative: "bg-negative-soft text-negative-text border-negative/20",
  positive: "bg-positive-soft text-positive-text border-positive/20",
  attention: "bg-attention-soft text-attention-text border-attention/25",
};

/**
 * "Urgent", in sentence case: a first capital, the rest as written,
 * except that a word shouted in capitals is brought down. "USD/PKR" is
 * an abbreviation and stays; "URGENT" is a style and does not.
 */
export function sentenceCase(value: string): string {
  const trimmed = value.trim();
  if (!trimmed) return trimmed;
  const shouted = trimmed.length > 1 && trimmed === trimmed.toUpperCase() && !/[\/.\d]/.test(trimmed);
  const body = shouted ? trimmed.toLowerCase() : trimmed;
  return body.charAt(0).toUpperCase() + body.slice(1);
}

/** A small label that says what kind of thing this is. Never decoration. */
export function Badge({
  tone = "neutral",
  children,
  className,
}: {
  tone?: BadgeTone;
  children: React.ReactNode;
  className?: string;
}) {
  const text = typeof children === "string" ? sentenceCase(children) : children;
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-control border px-1.5 py-0.5 text-min font-medium whitespace-nowrap",
        TONE[tone],
        className
      )}
    >
      {text}
    </span>
  );
}

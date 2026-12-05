import { cn } from "@/lib/cn";

/**
 * The pieces every page is built from.
 *
 * Deliberately small and unstyled-looking. The brief rules out the generic
 * component-library appearance, and the way to avoid it is not a different
 * library — it is a short list of pieces with one visual idea behind them:
 * ivory ground, hairline border, no shadow worth noticing, and colour used
 * only where it carries meaning.
 *
 * A `tone` names what something means, never what colour it is. What tone a
 * cost or a saving gets is decided here, once.
 */

export type Tone = "neutral" | "cost" | "saving" | "caution";

const TONE_TEXT: Record<Tone, string> = {
  neutral: "text-ink",
  cost: "text-terracotta-ink",
  saving: "text-olive-ink",
  caution: "text-gold-ink",
};

const TONE_CHIP: Record<Tone, string> = {
  neutral: "bg-ivory text-ink-muted border-line",
  cost: "bg-terracotta-soft text-terracotta-ink border-terracotta/20",
  saving: "bg-olive-soft text-olive-ink border-olive/20",
  caution: "bg-gold-soft text-gold-ink border-gold/25",
};

export function Card({
  className,
  children,
}: {
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <section
      className={cn(
        "rounded-lg border border-line bg-paper shadow-[var(--shadow-card)]",
        className
      )}
    >
      {children}
    </section>
  );
}

export function CardHeader({
  title,
  hint,
  action,
}: {
  title: string;
  hint?: string;
  action?: React.ReactNode;
}) {
  return (
    <header className="flex items-start justify-between gap-4 border-b border-line px-4 py-3">
      <div className="min-w-0">
        <h2 className="text-sm font-semibold tracking-tight">{title}</h2>
        {hint && <p className="mt-0.5 text-xs text-ink-subtle">{hint}</p>}
      </div>
      {action}
    </header>
  );
}

export function CardBody({
  className,
  children,
}: {
  className?: string;
  children: React.ReactNode;
}) {
  return <div className={cn("px-4 py-3", className)}>{children}</div>;
}

export function Chip({
  tone = "neutral",
  children,
}: {
  tone?: Tone;
  children: React.ReactNode;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-sm border px-1.5 py-0.5 text-2xs font-medium whitespace-nowrap",
        TONE_CHIP[tone]
      )}
    >
      {children}
    </span>
  );
}

export function Stat({
  label,
  value,
  hint,
  tone = "neutral",
}: {
  label: string;
  value: React.ReactNode;
  hint?: React.ReactNode;
  tone?: Tone;
}) {
  return (
    <div className="rounded-lg border border-line bg-paper px-4 py-3 shadow-[var(--shadow-card)]">
      <p className="text-2xs font-medium uppercase tracking-[0.07em] text-ink-subtle">
        {label}
      </p>
      <p className={cn("tabular mt-1.5 text-2xl leading-none font-semibold", TONE_TEXT[tone])}>
        {value}
      </p>
      {hint && <p className="mt-1.5 text-xs text-ink-subtle">{hint}</p>}
    </div>
  );
}

export function Empty({
  title,
  hint,
  action,
}: {
  title: string;
  hint?: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="rounded-lg border border-dashed border-line bg-paper/60 px-6 py-10 text-center">
      <p className="text-sm font-medium">{title}</p>
      {hint && <p className="mx-auto mt-1 max-w-prose text-xs text-ink-subtle">{hint}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function Button({
  variant = "secondary",
  className,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost";
}) {
  return (
    <button
      {...props}
      className={cn(
        "inline-flex items-center justify-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium",
        "transition-colors disabled:cursor-not-allowed disabled:opacity-50",
        variant === "primary" && "bg-charcoal text-ivory hover:bg-charcoal/90",
        variant === "secondary" &&
          "border border-line bg-paper text-ink hover:bg-ivory",
        variant === "ghost" && "text-ink-muted hover:bg-ivory hover:text-ink",
        className
      )}
    />
  );
}

/**
 * The sentence that must appear wherever an estimate does.
 *
 * A component rather than a string in each page, because a page that forgets
 * it publishes a number that reads as a fact.
 */
export function EstimateFootnote({ children }: { children?: React.ReactNode }) {
  return (
    <p className="mt-3 border-t border-line pt-2.5 text-2xs leading-relaxed text-ink-subtle">
      {children ?? (
        <>
          Estimate based on your profile and public data, not financial advice.
          The figures behind it were read out of the article; the arithmetic is
          ours and is shown in full.
        </>
      )}
    </p>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-md bg-line/60", className)} />;
}

import { Info } from "lucide-react";
import Link from "next/link";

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
  neutral: "text-text",
  cost: "text-negative-text",
  saving: "text-positive-text",
  caution: "text-attention-text",
};

const TONE_CHIP: Record<Tone, string> = {
  neutral: "bg-bg text-text-muted border-border",
  cost: "bg-negative-soft text-negative-text border-negative/20",
  saving: "bg-positive-soft text-positive-text border-positive/20",
  caution: "bg-attention-soft text-attention-text border-attention/25",
};

export function Card({
  className,
  children,
}: {
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <section className={cn("rounded-card border border-border bg-surface", className)}>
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
  /** A sentence about how to read the card. Behind a small mark: there for
   *  the reader who wants it, out of the way of the one who does not. It
   *  used to sit under every title, and twelve cards on a page made twelve
   *  paragraphs before a single figure. */
  help?: string;
  action?: React.ReactNode;
}) {
  return (
    <header className="flex items-center justify-between gap-4 border-b border-border px-5 py-3">
      <div className="flex min-w-0 items-center gap-1.5">
        <div className="min-w-0">
          <h2 className="truncate text-body font-semibold tracking-tight">{title}</h2>
          {hint && <p className="mt-0.5 text-small text-text-subtle">{hint}</p>}
        </div>
        {help && (
          <span
            role="img"
            aria-label={help}
            title={help}
            className="grid shrink-0 cursor-help text-text-subtle/70 hover:text-text-muted"
          >
            <Info className="h-3.5 w-3.5" aria-hidden="true" />
          </span>
        )}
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
  return <div className={cn("px-5 py-3", className)}>{children}</div>;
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
        "inline-flex items-center rounded-control border px-1.5 py-0.5 text-min font-medium whitespace-nowrap",
        TONE_CHIP[tone]
      )}
    >
      {children}
    </span>
  );
}

/**
 * One figure with its label.
 *
 * With `href` the whole tile is a link to the page that explains the figure,
 * and says so on hover. A number a reader cannot click through is a number
 * they have to go looking for, and the tile already knows where.
 */
export function Stat({
  label,
  value,
  hint,
  tone = "neutral",
  href,
  flush = false,
}: {
  label: string;
  value: React.ReactNode;
  hint?: React.ReactNode;
  tone?: Tone;
  href?: string;
  /** No frame of its own: for a row of figures inside one card, divided by
   *  hairlines, rather than a row of boxes. */
  flush?: boolean;
}) {
  const body = (
    <>
      <p className="text-min font-medium tracking-[0.1em] text-text-subtle uppercase">{label}</p>
      <p className={cn("tabular mt-2 font-serif text-h1 leading-none", TONE_TEXT[tone])}>
        {value}
      </p>
      {hint && <p className="mt-2 text-small text-text-subtle">{hint}</p>}
    </>
  );
  const frame = flush
    ? "block px-5 py-4"
    : "block rounded-card border border-border bg-surface px-5 py-4";

  if (href) {
    return (
      <Link
        href={href}
        className={cn(
          frame,
          "transition-colors",
          flush ? "hover:bg-sunken/60" : "hover:border-border-control"
        )}
      >
        {body}
      </Link>
    );
  }
  return <div className={frame}>{body}</div>;
}

/**
 * The line that names a page, and the sentence under it that says what it
 * is for. One component so every page opens the same way: a serif title,
 * a plain lede, and whatever control belongs at the top right.
 */
export function PageHeader({
  title,
  lede,
  action,
  as: level = "h1",
  id,
}: {
  title: string;
  lede?: React.ReactNode;
  action?: React.ReactNode;
  /** `h2` when the header opens a section inside another page. */
  as?: "h1" | "h2";
  /** An anchor a link can reach, for a section inside a page. */
  id?: string;
}) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
      <div className="min-w-0">
        {level === "h1" ? (
          <h1 id={id} className="scroll-mt-20 font-serif text-h1 font-semibold tracking-tight">
            {title}
          </h1>
        ) : (
          <h2 id={id} className="scroll-mt-20 text-h2 font-semibold tracking-tight">
            {title}
          </h2>
        )}
        {lede && <p className="mt-1.5 max-w-xl text-body text-text-subtle">{lede}</p>}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </header>
  );
}

/**
 * A short row of mutually exclusive choices: a window, an order, a range.
 *
 * Buttons rather than a `<select>`, because every choice is visible and one
 * click away, and there are never more than five. A radio group to a
 * screen reader.
 */
export function Segmented<T extends string | number>({
  options,
  value,
  onChange,
  label,
  size = "sm",
}: {
  options: Array<{ value: T; label: string }>;
  value: T;
  onChange: (value: T) => void;
  label: string;
  size?: "sm" | "xs";
}) {
  return (
    <div
      role="radiogroup"
      aria-label={label}
      className="inline-flex items-center rounded-control border border-border bg-surface p-0.5"
    >
      {options.map((option) => {
        const selected = option.value === value;
        return (
          <button
            key={String(option.value)}
            type="button"
            role="radio"
            aria-checked={selected}
            onClick={() => onChange(option.value)}
            className={cn(
              "rounded-control px-2.5 font-medium whitespace-nowrap transition-colors",
              size === "sm" ? "py-1 text-small" : "py-0.5 text-min",
              selected ? "bg-primary text-on-primary" : "text-text-muted hover:text-text"
            )}
          >
            {option.label}
          </button>
        );
      })}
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
    <div className="rounded-card border border-dashed border-border bg-surface/60 px-6 py-10 text-center">
      <p className="text-body font-medium">{title}</p>
      {hint && <p className="mx-auto mt-1 max-w-prose text-small text-text-subtle">{hint}</p>}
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
        "inline-flex items-center justify-center gap-1.5 rounded-control px-3 py-1.5 text-body font-medium",
        "transition-colors disabled:cursor-not-allowed disabled:opacity-50",
        variant === "primary" && "bg-primary text-on-primary hover:bg-primary/90",
        variant === "secondary" &&
          "border border-border bg-surface text-text hover:bg-sunken",
        variant === "ghost" && "text-text-muted hover:bg-sunken hover:text-text",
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
    <p className="text-min leading-relaxed text-text-subtle">
      {children ?? (
        <>Estimates are based on your profile and public figures, not financial advice.</>
      )}
    </p>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-control bg-border/60", className)} />;
}

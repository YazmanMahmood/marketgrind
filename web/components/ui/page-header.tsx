/**
 * The line that names a page, and the sentence under it that says what it
 * is for. One component so every page opens the same way: a serif title,
 * a plain lede, and whatever control belongs at the end of the line.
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
      {action && <div className="min-w-0 max-w-full">{action}</div>}
    </header>
  );
}

/**
 * The sentence that must appear wherever an estimate does. A component
 * rather than a string in each page, because a page that forgets it
 * publishes a number that reads as a fact.
 */
export function EstimateFootnote({ children }: { children?: React.ReactNode }) {
  return (
    <p className="text-min leading-relaxed text-text-subtle">
      {children ?? <>Estimates are based on your profile and public figures, not financial advice.</>}
    </p>
  );
}

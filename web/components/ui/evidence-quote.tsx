import { cn } from "@/lib/cn";
import { safeHttpUrl } from "@/lib/format";

/**
 * The sentence a figure was found in.
 *
 * Every number the product shows was read out of an article, and this is
 * how the reader checks: the quoted sentence, in the publisher's words,
 * and a link to the page it came from. A 2px line on the start edge and
 * italic muted text, so a quote never reads as our own claim.
 */
export function EvidenceQuote({
  quote,
  sourceName,
  sourceUrl,
  when,
  className,
}: {
  quote: string;
  sourceName?: string | null;
  sourceUrl?: string | null;
  /** A formatted date, when the article's own is known. */
  when?: string | null;
  className?: string;
}) {
  const href = safeHttpUrl(sourceUrl);
  return (
    <figure className={cn("border-s-2 border-border-control ps-3", className)}>
      <blockquote className="text-body text-text-muted italic">\u201c{quote}\u201d</blockquote>
      {(sourceName || when) && (
        <figcaption className="mt-1 text-small text-text-subtle">
          {href ? (
            <a
              href={href}
              target="_blank"
              rel="noopener noreferrer"
              className="underline-offset-2 hover:text-text hover:underline"
            >
              {sourceName ?? "Source"}
            </a>
          ) : (
            sourceName
          )}
          {sourceName && when ? " · " : null}
          {when}
        </figcaption>
      )}
    </figure>
  );
}

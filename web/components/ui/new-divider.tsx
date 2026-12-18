/**
 * The line between what is new since the reader's last visit and what
 * they have seen before. Drawn once, above the first item that is not new,
 * and only when something above it is.
 */
export function NewDivider({ count }: { count: number }) {
  return (
    <div role="separator" aria-label={`${count} new since your last visit`} className="my-1 flex items-center gap-3">
      <span className="h-px flex-1 bg-primary/40" aria-hidden="true" />
      <span className="text-overline uppercase text-primary">
        {count} new since your last visit
      </span>
      <span className="h-px flex-1 bg-primary/40" aria-hidden="true" />
    </div>
  );
}

/**
 * Where the divider goes in a list ordered newest first: the index of the
 * first item that is not new, when at least one before it is. -1 for none.
 */
export function dividerIndex(items: Array<{ isNew?: boolean }>): number {
  const first = items.findIndex((item) => !item.isNew);
  return first > 0 ? first : -1;
}

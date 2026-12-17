import { Skeleton } from "@/components/ui/primitives";

/**
 * Shown inside the shell while a page's code is on its way.
 *
 * Each page draws its own skeleton once it is running and waiting on data;
 * this covers the moment before that, when the route's chunk has not
 * arrived yet, so navigation never shows a blank main column. The shape is
 * the common one: a title, a row of figures, a card.
 */
export default function Loading() {
  return (
    <div className="space-y-6" role="status" aria-label="Loading">
      <Skeleton className="h-9 w-48" />
      <Skeleton className="h-24" />
      <Skeleton className="h-72" />
    </div>
  );
}

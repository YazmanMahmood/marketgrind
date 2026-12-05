/**
 * How numbers are written. One place, because a figure formatted two ways in
 * two components is how a product stops looking deliberate.
 *
 * The rules here are carried over from the Python side, where they were
 * arrived at the hard way. Three of them exist because getting them wrong
 * shipped a visible bug:
 *
 *   - A saving is a negative band, so dropping the sign reverses its ends.
 *     `range()` orders them. This was wrong in three separate renderings
 *     before it was centralised.
 *   - Below a hundredth of a per cent, print a threshold rather than "0.00%".
 *     "The rupee strengthened 0.00%" reads as a bug.
 *   - Rupees get three significant figures and lakh/crore above a lakh,
 *     because every figure here is an estimate carrying a wide band and
 *     "Rs 6,192.37" claims a precision the arithmetic does not have.
 */

/** A fraction as a percentage. 0.0123 -> "1.23%". */
export function percent(value: number | null | undefined, signed = false): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  const scaled = Math.abs(value) * 100;
  const sign = signed && value !== 0 ? (value > 0 ? "+" : "−") : "";

  if (scaled === 0) return "0%";
  if (scaled >= 10) return `${sign}${scaled.toFixed(0)}%`;
  if (scaled >= 1) return `${sign}${scaled.toFixed(1)}%`;
  if (scaled >= 0.01) return `${sign}${scaled.toFixed(2)}%`;
  return "under 0.01%";
}

/**
 * Percentage *points*, which are not percentages.
 *
 * A policy rate going from 20% to 21% rose one percentage point, not one per
 * cent. The brief asks for the two to be kept apart in the interface, and
 * the only reliable way is to never format one with the other's function.
 */
export function points(value: number | null | undefined, signed = true): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  const sign = signed && value !== 0 ? (value > 0 ? "+" : "−") : "";
  return `${sign}${Math.abs(value).toFixed(2).replace(/\.00$/, "")} pp`;
}

/** Rupees, written the way they are read in Pakistan. */
export function rupees(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  const sign = value < 0 ? "−" : "";
  const amount = Math.abs(value);

  if (amount >= 10_000_000) return `${sign}Rs ${threeFigures(amount / 10_000_000)} crore`;
  if (amount >= 100_000) return `${sign}Rs ${threeFigures(amount / 100_000)} lakh`;
  if (amount >= 1000) {
    return `${sign}Rs ${Math.round(amount / 100) * 100}`.replace(
      /\B(?=(\d{3})+(?!\d))/g,
      ","
    );
  }
  return `${sign}Rs ${Math.round(amount)}`;
}

function threeFigures(value: number): string {
  if (value >= 100) return value.toFixed(0);
  if (value >= 10) return value.toFixed(0);
  return value.toFixed(1);
}

/**
 * Two ends of a band, smallest first, formatted.
 *
 * Never a midpoint. The width is the uncertainty the backend went to some
 * trouble to preserve, and collapsing it here would throw that away at the
 * last possible moment.
 */
export function range(
  low: number | null | undefined,
  high: number | null | undefined,
  format: (value: number | null | undefined) => string
): string {
  if (low === null || low === undefined || high === null || high === undefined) return "—";
  const [first, second] = Math.abs(low) <= Math.abs(high) ? [low, high] : [high, low];
  return `${format(Math.abs(first))} – ${format(Math.abs(second))}`;
}

/** Whether a band is a saving rather than a cost. */
export function isSaving(low: number | null, high: number | null): boolean {
  if (low === null || high === null) return false;
  return low + high < 0;
}

export function shortDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}

export function fullDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

/** "4 hours ago". Business readers check this product in the morning. */
export function ago(value: string | null | undefined): string {
  if (!value) return "—";
  const then = new Date(value).getTime();
  if (Number.isNaN(then)) return "—";

  const minutes = Math.floor((Date.now() - then) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 30) return `${days}d ago`;
  return fullDate(value);
}

export function titleCase(value: string | null | undefined): string {
  if (!value) return "";
  return value.replace(/[_-]/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

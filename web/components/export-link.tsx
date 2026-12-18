import { Download } from "lucide-react";

/**
 * A CSV of what this page shows. A plain link: the API answers with a file
 * download, so no script and nothing kept in the browser.
 */
export function ExportLink({ kind, label = "Download CSV" }: { kind: "feed" | "prices" | "estimates"; label?: string }) {
  return (
    <a
      href={`/api/v1/export/${kind}.csv`}
      download
      className="inline-flex h-9 items-center gap-1.5 rounded-control px-2.5 text-small text-text-muted hover:bg-sunken hover:text-text"
    >
      <Download className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
      {label}
    </a>
  );
}

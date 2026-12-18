"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Button, Card, CardBody, CardHeader, useToast } from "@/components/ui/primitives";
import { ApiError, api } from "@/lib/api";

const RELATIONSHIPS = [
  { value: "competitor", label: "Competitor" },
  { value: "customer", label: "Customer" },
  { value: "supplier", label: "Supplier" },
  { value: "other", label: "Other" },
];

const FIELD =
  "w-full rounded-control border border-border-control bg-surface px-2.5 py-1.5 text-small text-text placeholder:text-text-subtle";

type Imported = { added: string[]; updated: string[]; skipped: Array<{ line: number; reason: string }> };

/**
 * Two faster ways to watch companies: paste a website (the company is named
 * as the site names itself), or import a CSV of name, website and
 * relationship. Both add through the same path as naming a company by hand.
 */
export function QuickAdd() {
  const client = useQueryClient();
  const toast = useToast();
  const [url, setUrl] = useState("");
  const [relationship, setRelationship] = useState("competitor");
  const [imported, setImported] = useState<Imported | null>(null);
  const refresh = () => client.invalidateQueries({ queryKey: ["competitors"] });

  const fromUrl = useMutation({
    mutationFn: () => api.watchFromUrl(url.trim(), relationship),
    onSuccess: (company) => {
      setUrl("");
      toast({ title: `Watching ${company.name}`, tone: "positive" });
      return refresh();
    },
  });
  const fromCsv = useMutation({
    mutationFn: (text: string) => api.importCompanies(text),
    onSuccess: (result) => {
      setImported(result);
      return refresh();
    },
  });

  return (
    <Card>
      <CardHeader
        title="Add companies quickly"
        help="Paste a company's website, or import a CSV with a name column and, if you like, website and relationship columns."
      />
      <CardBody className="space-y-4">
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (url.trim()) fromUrl.mutate();
          }}
        >
          <label className="min-w-[14rem] flex-1 text-small text-text-muted">
            Website
            <input
              value={url}
              onChange={(event) => setUrl(event.target.value)}
              placeholder="example.com"
              inputMode="url"
              className={`mt-1 ${FIELD}`}
            />
          </label>
          <label className="text-small text-text-muted">
            They are your
            <select value={relationship} onChange={(event) => setRelationship(event.target.value)} className={`mt-1 ${FIELD}`}>
              {RELATIONSHIPS.map((row) => (
                <option key={row.value} value={row.value}>
                  {row.label}
                </option>
              ))}
            </select>
          </label>
          <Button type="submit" variant="primary" loading={fromUrl.isPending} disabled={!url.trim()}>
            Add from website
          </Button>
        </form>
        {fromUrl.error && (
          <p role="alert" className="text-small text-negative-text">
            {fromUrl.error instanceof ApiError ? fromUrl.error.message : "That did not work."}
          </p>
        )}

        <div className="space-y-2">
          <label className="block text-small text-text-muted">
            Import a CSV
            <input
              type="file"
              accept=".csv,text/csv"
              className="mt-1 block text-small"
              onChange={(event) => {
                const file = event.target.files?.[0];
                if (!file) return;
                if (file.size > 200_000) {
                  toast({ title: "That file is too large. Up to 200 rows are read.", tone: "negative" });
                  return;
                }
                void file.text().then((text) => fromCsv.mutate(text));
                event.target.value = "";
              }}
            />
          </label>
          {imported && (
            <div className="text-small text-text-muted" role="status">
              <p>
                {imported.added.length} added, {imported.updated.length} already watched
                {imported.skipped.length > 0 ? `, ${imported.skipped.length} skipped` : ""}.
              </p>
              {imported.skipped.length > 0 && (
                <ul className="mt-1 list-disc ps-5">
                  {imported.skipped.slice(0, 10).map((row) => (
                    <li key={`${row.line}-${row.reason}`}>
                      Line {row.line}: {row.reason}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      </CardBody>
    </Card>
  );
}

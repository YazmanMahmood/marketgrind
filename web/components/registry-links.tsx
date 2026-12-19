"use client";

import { useQuery } from "@tanstack/react-query";
import { ExternalLink } from "lucide-react";

import { Card, CardBody, CardHeader } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { registriesFor } from "@/lib/registries";

/**
 * "Look it up": the official company register for each market the business
 * follows, opened by the reader with this company's name. Nothing when no
 * followed market has one.
 */
export function RegistryLinks({ name }: { name: string }) {
  const me = useQuery({ queryKey: ["me"], queryFn: api.me });
  const markets = me.data?.business?.markets ?? [];
  const rows = registriesFor(Array.isArray(markets) ? markets : []);
  if (rows.length === 0) return null;
  return (
    <Card>
      <CardHeader title="Look it up" help="Official company registers for your markets. They open in a new tab; we do not read them for you." />
      <CardBody>
        <ul className="space-y-2 text-small">
          {rows.map((row) => (
            <li key={row.country}>
              <a
                href={row.url(name)}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 font-medium text-text underline underline-offset-2"
              >
                {row.searchable ? `Search ${row.name} for ${name}` : row.name}
                <ExternalLink className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden="true" />
              </a>
              {row.note && <p className="text-min text-text-subtle">{row.note}</p>}
            </li>
          ))}
        </ul>
      </CardBody>
    </Card>
  );
}

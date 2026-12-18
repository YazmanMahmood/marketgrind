"use client";

import * as Dialog from "@radix-ui/react-dialog";
import { useQuery } from "@tanstack/react-query";
import {
  Banknote,
  CornerDownLeft,
  FileText,
  MessageSquare,
  Search,
  Swords,
  type LucideIcon,
} from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useId, useMemo, useState } from "react";

import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { NAV, SECTIONS } from "@/lib/nav";

/**
 * The command palette: Ctrl/⌘ K, or "/" anywhere.
 *
 * One box that reaches every page, every company the reader watches, every
 * price on their list and anything in their own feed, plus a line that
 * takes what they typed to Ask. Pages are matched here from the menu's own
 * table; the rest comes from `GET /api/v1/search`, which answers only with
 * the reader's own things. Nothing here is a new destination: every result
 * is a page that already exists.
 *
 * Built on the Radix dialog the mobile menu already uses, with a listbox
 * driven by the arrow keys and Enter, not a new library.
 */

interface Row {
  id: string;
  group: string;
  label: string;
  detail?: string | null;
  href: string;
  icon: LucideIcon;
}

export const PAGES: Row[] = [
  ...NAV[0].items.map((item) => ({
    id: `page:${item.href}`,
    group: "Pages",
    label: item.label,
    href: item.href,
    icon: item.icon,
  })),
  ...SECTIONS.flatMap((section) =>
    section.tabs
      .filter((tab) => tab.href !== section.root)
      .map((tab) => ({
        id: `page:${tab.href}`,
        group: "Pages",
        label: `${section.label}: ${tab.label}`,
        href: tab.href,
        icon: FileText,
      }))
  ),
];

const ICONS: Record<string, LucideIcon> = { company: Swords, price: Banknote, item: FileText };
const GROUPS: Record<string, string> = { company: "Companies", price: "Prices", item: "Feed" };

export function CommandPalette({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const router = useRouter();
  const [text, setText] = useState("");
  const [typed, setTyped] = useState("");
  const [active, setActive] = useState(0);
  const listId = useId();

  // A short pause before asking the server, so a reader typing a word does
  // not send one request per letter.
  useEffect(() => {
    const timer = window.setTimeout(() => setTyped(text.trim()), 200);
    return () => window.clearTimeout(timer);
  }, [text]);

  const search = useQuery({
    queryKey: ["search", typed],
    queryFn: () => api.search(typed),
    enabled: open && typed.length >= 2,
    staleTime: 30_000,
  });

  const rows = useMemo<Row[]>(() => {
    const needle = text.trim().toLowerCase();
    const pages = needle
      ? PAGES.filter((row) => row.label.toLowerCase().includes(needle))
      : PAGES.slice(0, 6);
    const found: Row[] = [];
    if (search.data && typed.length >= 2) {
      for (const hit of [...search.data.companies, ...search.data.prices, ...search.data.items]) {
        found.push({
          id: `${hit.kind}:${hit.href}`,
          group: GROUPS[hit.kind] ?? "Results",
          label: hit.label,
          detail: hit.detail,
          href: hit.href,
          icon: ICONS[hit.kind] ?? FileText,
        });
      }
    }
    const ask: Row[] = needle
      ? [
          {
            id: "ask",
            group: "Ask",
            label: `Ask: ${text.trim()}`,
            href: `/ask?q=${encodeURIComponent(text.trim())}`,
            icon: MessageSquare,
          },
        ]
      : [];
    return [...pages, ...found, ...ask];
  }, [text, typed, search.data]);

  const current = Math.min(active, Math.max(rows.length - 1, 0));

  function close() {
    onOpenChange(false);
    setText("");
    setActive(0);
  }

  function go(row: Row | undefined) {
    if (!row) return;
    close();
    router.push(row.href);
  }

  return (
    <Dialog.Root
      open={open}
      onOpenChange={(next) => {
        if (next) onOpenChange(true);
        else close();
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/40" />
        <Dialog.Content
          className="fixed start-1/2 top-[12vh] z-50 w-[min(36rem,calc(100vw-2rem))] -translate-x-1/2 rounded-card border border-border bg-surface shadow-float rtl:translate-x-1/2"
          aria-describedby={undefined}
        >
          <Dialog.Title className="sr-only">Command palette</Dialog.Title>
          <div className="flex items-center gap-2 border-b border-border px-3">
            <Search className="h-4 w-4 shrink-0 text-text-subtle" strokeWidth={1.75} aria-hidden="true" />
            <input
              autoFocus
              value={text}
              onChange={(event) => {
                setText(event.target.value);
                setActive(0);
              }}
              onKeyDown={(event) => {
                if (event.key === "ArrowDown") {
                  event.preventDefault();
                  setActive(Math.min(current + 1, rows.length - 1));
                } else if (event.key === "ArrowUp") {
                  event.preventDefault();
                  setActive(Math.max(current - 1, 0));
                } else if (event.key === "Enter") {
                  event.preventDefault();
                  go(rows[current]);
                }
              }}
              role="combobox"
              aria-expanded="true"
              aria-controls={listId}
              aria-activedescendant={rows[current] ? `${listId}-${current}` : undefined}
              aria-label="Go to a page, company, price or feed item, or ask a question"
              placeholder="Go to, search, or ask…"
              className="h-12 w-full bg-transparent text-body outline-none placeholder:text-text-subtle"
            />
          </div>
          <ul id={listId} role="listbox" aria-label="Results" className="max-h-[50vh] overflow-y-auto p-1.5">
            {rows.length === 0 && (
              <li role="presentation" className="px-3 py-6 text-center text-small text-text-subtle">
                Nothing matches.
              </li>
            )}
            {rows.map((row, index) => {
              const Icon = row.icon;
              const first = index === 0 || rows[index - 1].group !== row.group;
              return (
                <li key={row.id} role="presentation">
                  {first && (
                    <p className="px-2 pb-1 pt-2 text-overline uppercase text-text-subtle" aria-hidden="true">
                      {row.group}
                    </p>
                  )}
                  <div
                    id={`${listId}-${index}`}
                    role="option"
                    aria-selected={index === current}
                    onMouseEnter={() => setActive(index)}
                    onClick={() => go(row)}
                    className={cn(
                      "flex min-h-10 cursor-pointer items-center gap-2.5 rounded-control px-2 text-body",
                      index === current ? "bg-sunken text-text" : "text-text-muted"
                    )}
                  >
                    <Icon className="h-4 w-4 shrink-0" strokeWidth={1.75} aria-hidden="true" />
                    <span className="min-w-0 flex-1 truncate">{row.label}</span>
                    {row.detail && (
                      <span className="max-w-[40%] shrink-0 truncate text-small text-text-subtle">{row.detail}</span>
                    )}
                    {index === current && (
                      <CornerDownLeft className="h-3.5 w-3.5 shrink-0 text-text-subtle" strokeWidth={1.75} aria-hidden="true" />
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
          <p className="border-t border-border px-3 py-2 text-min text-text-subtle">
            ↑ ↓ to move · Enter to open · Esc to close · ? for every shortcut
          </p>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

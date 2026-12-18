"use client";

import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";

import { SHORTCUTS } from "@/lib/shortcuts";

/** The `?` sheet: every shortcut, read from the same list that binds them. */
export function ShortcutSheet({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const scopes = Array.from(new Set(SHORTCUTS.map((item) => item.scope)));
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/40" />
        <Dialog.Content
          aria-describedby={undefined}
          className="fixed start-1/2 top-[10vh] z-50 max-h-[80vh] w-[min(30rem,calc(100vw-2rem))] -translate-x-1/2 overflow-y-auto rounded-card border border-border bg-surface p-5 shadow-float rtl:translate-x-1/2"
        >
          <div className="mb-3 flex items-center justify-between gap-3">
            <Dialog.Title className="text-h3 font-semibold">Keyboard shortcuts</Dialog.Title>
            <Dialog.Close
              aria-label="Close"
              className="grid h-10 w-10 place-items-center rounded-control text-text-muted hover:bg-sunken"
            >
              <X className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
            </Dialog.Close>
          </div>
          {scopes.map((scope) => (
            <section key={scope} className="mb-4 last:mb-0">
              <h3 className="mb-1.5 text-overline uppercase text-text-subtle">{scope}</h3>
              <dl className="divide-y divide-border">
                {SHORTCUTS.filter((item) => item.scope === scope).map((item) => (
                  <div key={item.keys} className="flex items-center justify-between gap-4 py-1.5">
                    <dt className="text-body text-text-muted">{item.label}</dt>
                    <dd className="flex shrink-0 gap-1">
                      {item.keys.split(" ").map((key) => (
                        <kbd
                          key={key}
                          className="min-w-6 rounded-control border border-border bg-sunken px-1.5 py-0.5 text-center font-mono text-small text-text"
                        >
                          {key}
                        </kbd>
                      ))}
                    </dd>
                  </div>
                ))}
              </dl>
            </section>
          ))}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

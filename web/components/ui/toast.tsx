"use client";

import { X } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";

import { cn } from "@/lib/cn";

export type ToastTone = "neutral" | "positive" | "negative";

export interface ToastInput {
  title: string;
  description?: string;
  tone?: ToastTone;
  /** One button in the toast, for "Undo". Pressing it also closes the toast. */
  action?: { label: string; onClick: () => void };
}

interface ToastItem extends ToastInput {
  id: number;
}

const ToastContext = createContext<(toast: ToastInput) => void>(() => {});

/** How long a toast stays. Long enough to read twice, short enough to forget. */
export const TOAST_MS = 5000;

const DOT: Record<ToastTone, string> = {
  neutral: "bg-chart-neutral",
  positive: "bg-positive",
  negative: "bg-negative",
};

/**
 * Confirmations.
 *
 * "Saved" and "Sent" are the whole message; a toast carries them to the
 * corner and takes them away again. A polite live region reads each one
 * once. Hovering a toast holds it; the close button ends it; otherwise it
 * leaves after five seconds. Mounted once, in Providers, so any page can
 * `useToast()` without wiring.
 */
export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const next = useRef(1);

  const dismiss = useCallback((id: number) => {
    setToasts((current) => current.filter((toast) => toast.id !== id));
  }, []);

  const toast = useCallback((input: ToastInput) => {
    const id = next.current++;
    setToasts((current) => [...current.slice(-2), { ...input, id }]);
  }, []);

  return (
    <ToastContext.Provider value={toast}>
      {children}
      <div
        role="status"
        aria-live="polite"
        className="pointer-events-none fixed inset-x-4 bottom-20 z-50 flex flex-col items-end gap-2 md:inset-x-auto md:end-4 md:bottom-4"
        style={{ paddingBottom: "env(safe-area-inset-bottom, 0px)" }}
      >
        {toasts.map((item) => (
          <Toast key={item.id} item={item} onDismiss={() => dismiss(item.id)} />
        ))}
      </div>
    </ToastContext.Provider>
  );
}

function Toast({ item, onDismiss }: { item: ToastItem; onDismiss: () => void }) {
  const [held, setHeld] = useState(false);

  useEffect(() => {
    if (held) return;
    const timer = window.setTimeout(onDismiss, TOAST_MS);
    return () => window.clearTimeout(timer);
  }, [held, onDismiss]);

  return (
    <div
      onMouseEnter={() => setHeld(true)}
      onMouseLeave={() => setHeld(false)}
      onFocus={() => setHeld(true)}
      onBlur={() => setHeld(false)}
      className={cn(
        "rise pointer-events-auto flex w-full max-w-sm items-start gap-2.5 rounded-card border border-border bg-surface p-3 shadow-float"
      )}
    >
      <span aria-hidden="true" className={cn("mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full", DOT[item.tone ?? "neutral"])} />
      <div className="min-w-0 flex-1">
        <p className="text-body font-medium text-text">{item.title}</p>
        {item.description && <p className="mt-0.5 text-small text-text-muted">{item.description}</p>}
      </div>
      {item.action && (
        <button
          type="button"
          onClick={() => {
            item.action?.onClick();
            onDismiss();
          }}
          className="-my-1 min-h-8 shrink-0 rounded-control px-2 text-small font-semibold text-text underline underline-offset-2 hover:bg-sunken"
        >
          {item.action.label}
        </button>
      )}
      <button
        type="button"
        onClick={onDismiss}
        aria-label="Dismiss"
        className="-m-1 grid h-8 w-8 shrink-0 place-items-center rounded-control text-text-muted hover:bg-sunken hover:text-text"
      >
        <X className="h-4 w-4" strokeWidth={1.75} aria-hidden="true" />
      </button>
    </div>
  );
}

export function useToast(): (toast: ToastInput) => void {
  return useContext(ToastContext);
}

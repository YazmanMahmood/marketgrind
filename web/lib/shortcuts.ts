"use client";

import { useEffect, useLayoutEffect, useRef } from "react";

/**
 * Keyboard shortcuts, one hook for every page that offers them.
 *
 * A binding is either one key ("/", "?", "j") or a two-key sequence typed
 * within a second ("g t"). Nothing fires while the reader is typing in a
 * field, a select or anything editable: a shortcut that eats the letter
 * "s" out of a search box is a bug, not a feature. Modifier chords are left
 * alone except the one the palette owns (Ctrl/⌘ K), which is handled by
 * the palette itself.
 *
 * The sheet that `?` opens reads `SHORTCUTS`, so the list a reader is
 * shown and the keys that work cannot disagree.
 */

export interface Shortcut {
  keys: string;
  label: string;
  /** Where it works. "Everywhere" or a page name. */
  scope: string;
}

export const SHORTCUTS: Shortcut[] = [
  { keys: "Ctrl K", label: "Open the command palette (⌘ K on a Mac)", scope: "Everywhere" },
  { keys: "/", label: "Search", scope: "Everywhere" },
  { keys: "?", label: "Show these shortcuts", scope: "Everywhere" },
  { keys: "g t", label: "Go to Today", scope: "Everywhere" },
  { keys: "g f", label: "Go to Feed", scope: "Everywhere" },
  { keys: "g c", label: "Go to Competitors", scope: "Everywhere" },
  { keys: "g p", label: "Go to Costs & prices", scope: "Everywhere" },
  { keys: "g m", label: "Go to Market", scope: "Everywhere" },
  { keys: "g a", label: "Go to Ask", scope: "Everywhere" },
  { keys: "j", label: "Next item", scope: "Feed" },
  { keys: "k", label: "Previous item", scope: "Feed" },
  { keys: "o", label: "Open or close the item in place", scope: "Feed" },
  { keys: "Enter", label: "Open the item's page", scope: "Feed" },
  { keys: "s", label: "Save or unsave the item", scope: "Feed" },
];

/** Whether a key event started inside something the reader types into. */
export function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName;
  return (
    tag === "INPUT" ||
    tag === "TEXTAREA" ||
    tag === "SELECT" ||
    target.isContentEditable
  );
}

const SEQUENCE_MS = 1000;

/**
 * Bind keys for as long as the calling component is mounted.
 *
 * `bindings` maps a key or a "g t" sequence to a handler. The handler map
 * may change on every render; the listener reads the latest through a ref
 * rather than re-binding.
 */
export function useShortcuts(bindings: Record<string, (event: KeyboardEvent) => void>): void {
  const latest = useRef(bindings);
  useLayoutEffect(() => {
    latest.current = bindings;
  });

  useEffect(() => {
    let pending: string | null = null;
    let pendingAt = 0;

    function onKey(event: KeyboardEvent) {
      if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
      if (isTyping(event.target)) return;
      const key = event.key.length === 1 ? event.key : event.key;
      const now = Date.now();

      if (pending && now - pendingAt < SEQUENCE_MS) {
        const handler = latest.current[`${pending} ${key}`];
        pending = null;
        if (handler) {
          event.preventDefault();
          handler(event);
          return;
        }
      }
      const starts = Object.keys(latest.current).some((name) => name.startsWith(`${key} `));
      if (starts) {
        pending = key;
        pendingAt = now;
        return;
      }
      const handler = latest.current[key];
      if (handler) {
        event.preventDefault();
        handler(event);
      }
    }

    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
}

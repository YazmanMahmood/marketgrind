/**
 * The sidebar's collapsed preference, as an external store.
 *
 * localStorage lives outside React, which is what `useSyncExternalStore` is
 * for. Reading it in an effect and calling setState also works, but costs a
 * second render pass on every mount — React's lint rule is right to object.
 *
 * Every access is wrapped. In a private window with site data blocked these
 * throw, and a sidebar preference is not worth a blank page. Expanded is both
 * the server snapshot and the fallback, so the first paint is identical
 * whether or not storage can be read.
 */

const KEY = "mg-sidebar";

const listeners = new Set<() => void>();

export function subscribeSidebar(listener: () => void): () => void {
  listeners.add(listener);
  // Another tab changing the preference should move this one too.
  window.addEventListener("storage", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}

export function getSidebarCollapsed(): boolean {
  try {
    return localStorage.getItem(KEY) === "collapsed";
  } catch {
    return false;
  }
}

/** On the server there is no storage, and expanded is the honest default. */
export function getSidebarServerSnapshot(): boolean {
  return false;
}

export function setSidebarCollapsed(collapsed: boolean): void {
  try {
    localStorage.setItem(KEY, collapsed ? "collapsed" : "expanded");
  } catch {
    /* nothing depends on this being remembered */
  }
  for (const listener of listeners) listener();
}

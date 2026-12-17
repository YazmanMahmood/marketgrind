/**
 * Light and dark, as an external store.
 *
 * Three preferences — light, dark, or follow the system — but the page only
 * ever carries one of two resolved values -- the `dark` class on `<html>`,
 * or its absence -- and the stylesheet keys off that class alone. Keeping "system" out of the CSS
 * means there is exactly one place that decides what the system says, and
 * it is here.
 *
 * The same shape as `lib/sidebar`: localStorage lives outside React, so
 * `useSyncExternalStore` is the right hook, every storage access is wrapped
 * because a private window throws, and the server snapshot is a fixed value
 * so the first paint is deterministic. The inline script in `app/layout.tsx`
 * applies the attribute before the first paint so a dark-mode reader never
 * sees an ivory flash; this module takes over once React is up.
 */

export type ThemePreference = "light" | "dark" | "system";
export type ResolvedTheme = "light" | "dark";

export const THEME_KEY = "mg-theme";

const listeners = new Set<() => void>();

function notify() {
  for (const listener of listeners) listener();
}

function systemTheme(): ResolvedTheme {
  try {
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  } catch {
    return "light";
  }
}

function isPreference(value: unknown): value is ThemePreference {
  return value === "light" || value === "dark" || value === "system";
}

export function getThemePreference(): ThemePreference {
  try {
    const stored = localStorage.getItem(THEME_KEY);
    return isPreference(stored) ? stored : "system";
  } catch {
    return "system";
  }
}

export function getResolvedTheme(): ResolvedTheme {
  const preference = getThemePreference();
  return preference === "system" ? systemTheme() : preference;
}

/** The server has no window and no storage. Light is the documented default. */
export function getServerTheme(): ResolvedTheme {
  return "light";
}

export function getServerPreference(): ThemePreference {
  return "system";
}

/**
 * Write the resolved value onto the document, where the stylesheet reads it.
 *
 * The class and nothing else: `color-scheme` is set per mode in the
 * stylesheet (`:root` light, `.dark` dark), so native controls follow this
 * toggle rather than the operating system. Setting it inline here would
 * override that for no gain.
 */
export function applyTheme(theme: ResolvedTheme): void {
  document.documentElement.classList.toggle("dark", theme === "dark");
}

export function setThemePreference(preference: ThemePreference): void {
  try {
    if (preference === "system") localStorage.removeItem(THEME_KEY);
    else localStorage.setItem(THEME_KEY, preference);
  } catch {
    /* the attribute below still changes; it just will not be remembered */
  }
  applyTheme(preference === "system" ? systemTheme() : preference);
  notify();
}

export function subscribeTheme(listener: () => void): () => void {
  listeners.add(listener);

  // Another tab changing the preference moves this one; the system changing
  // its mind (sunset, on a phone) moves a reader who chose "system".
  const onStorage = (event: StorageEvent) => {
    if (event.key !== null && event.key !== THEME_KEY) return;
    applyTheme(getResolvedTheme());
    listener();
  };
  const onSystem = () => {
    if (getThemePreference() === "system") {
      applyTheme(systemTheme());
      listener();
    }
  };

  window.addEventListener("storage", onStorage);
  let media: MediaQueryList | null = null;
  try {
    media = window.matchMedia("(prefers-color-scheme: dark)");
    media.addEventListener("change", onSystem);
  } catch {
    media = null;
  }

  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", onStorage);
    media?.removeEventListener("change", onSystem);
  };
}

/**
 * The script that runs before the first paint.
 *
 * A string rather than a module because it has to be inlined into the
 * document head: by the time any bundle loads, the ivory ground has already
 * been painted. It repeats the resolution logic above in the smallest
 * possible form and must stay in step with it.
 */
export const THEME_BOOT_SCRIPT = `(function(){try{var s=localStorage.getItem(${JSON.stringify(
  THEME_KEY
)});var t=s==="light"||s==="dark"?s:(window.matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light");var c=document.documentElement.classList;if(t==="dark")c.add("dark");else c.remove("dark");}catch(e){}})();`;

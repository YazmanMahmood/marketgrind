"use client";

import { useEffect } from "react";

/**
 * Registers public/sw.js: an offline page for the installed app, and the
 * handler for browser notifications. Production only, so a developer's
 * browser never holds a worker from an old build.
 */
export function ServiceWorker() {
  useEffect(() => {
    if (process.env.NODE_ENV !== "production" || !("serviceWorker" in navigator)) return;
    navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => {
      // An installation without it works exactly as before.
    });
  }, []);
  return null;
}

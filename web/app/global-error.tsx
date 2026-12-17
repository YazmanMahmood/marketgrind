"use client";

import { useEffect } from "react";

/**
 * The last resort: the root layout itself failed.
 *
 * This file replaces the whole document, so it carries its own `<html>`
 * and `<body>` and none of the stylesheet — the global styles arrive
 * through the layout that just failed. The colours are written out by hand
 * for that reason, the light ones, and the dark preference is honoured
 * with a media query because the theme script did not run either.
 */
export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <html lang="en">
      <head>
        <title>Something went wrong · MarketGrind</title>
        <meta name="robots" content="noindex" />
        <style>{`
          :root { color-scheme: light dark; }
          body { margin: 0; min-height: 100vh; display: grid; place-items: center;
                 background: #f5f4ef; color: #292b29;
                 font: 15px/1.55 ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
          @media (prefers-color-scheme: dark) { body { background: #1b1b19; color: #e9e7df; } }
          main { max-width: 28rem; padding: 1.5rem; text-align: center; }
          h1 { font-family: "Iowan Old Style", "Palatino Linotype", Palatino, Georgia, serif;
               font-size: 1.5rem; font-weight: 400; margin: 0.5rem 0 0; }
          p { margin: 0.75rem 0 0; font-size: 0.875rem; opacity: 0.8; }
          button { margin-top: 1.5rem; padding: 0.4rem 0.9rem; border-radius: 5px; border: 0;
                   background: #292b29; color: #f5f4ef; font: inherit; font-weight: 500; cursor: pointer; }
          @media (prefers-color-scheme: dark) { button { background: #e9e7df; color: #1b1b19; } }
        `}</style>
      </head>
      <body>
        <main id="main" role="alert">
          <h1>MarketGrind could not load.</h1>
          <p>The fault is on our side. Trying again usually works.</p>
          {error.digest && <p>Reference {error.digest}</p>}
          <button type="button" onClick={reset}>
            Try again
          </button>
        </main>
      </body>
    </html>
  );
}

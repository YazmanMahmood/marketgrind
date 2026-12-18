import { NextResponse, type NextRequest } from "next/server";

/**
 * The Content-Security-Policy, with a nonce.
 *
 * The policy used to be a fixed header in `next.config.ts` with
 * `script-src 'unsafe-inline'`, which was the honest thing to write at the
 * time: Next's own hydration scripts are inline, and so is the theme script
 * in the root layout, and a policy that blocked them would have blocked
 * the product. But `'unsafe-inline'` on scripts is the one allowance that
 * makes the rest of a CSP decorative — the injection a CSP exists to stop
 * is an inline script.
 *
 * So each request gets a nonce. Next reads it out of the policy on the
 * request headers and stamps it on every script it emits; the root layout
 * reads it from `x-nonce` and puts it on the theme script. `'strict-dynamic'`
 * then lets those trusted scripts load the chunks they need without the
 * chunk URLs having to be listed. The price is that pages are rendered on
 * each request rather than at build time, which for an application whose
 * every page is drawn from a signed-in reader's own data is no price at all.
 *
 * Styles keep `'unsafe-inline'`. The charts and the menu primitives write
 * style attributes, and a nonce cannot cover an attribute. An inline
 * `<style>` an attacker injected cannot run code, which is why the
 * compromise is on that side and not the other.
 *
 * The matcher leaves out the API (the Python application sets its own
 * headers on JSON) and the framework's static assets, which carry no HTML.
 */
export function proxy(request: NextRequest) {
  const nonce = Buffer.from(crypto.randomUUID()).toString("base64");
  const dev = process.env.NODE_ENV === "development";

  const csp = [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${dev ? " 'unsafe-eval'" : ""}`,
    "style-src 'self' 'unsafe-inline'",
    // No publisher's image is ever shown, so there is nothing to fetch from
    // another host. `data:` and `blob:` are what an inline SVG and a chart
    // export use.
    "img-src 'self' data: blob:",
    "font-src 'self' data:",
    `connect-src 'self'${dev ? " ws: wss:" : ""}`,
    // The service worker (public/sw.js). Named, because 'strict-dynamic'
    // makes script-src ignore 'self', and worker-src falls back to it.
    "worker-src 'self'",
    "manifest-src 'self'",
    "object-src 'none'",
    "frame-ancestors 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    ...(dev ? [] : ["upgrade-insecure-requests"]),
  ].join("; ");

  const requestHeaders = new Headers(request.headers);
  requestHeaders.set("x-nonce", nonce);
  requestHeaders.set("Content-Security-Policy", csp);

  const response = NextResponse.next({ request: { headers: requestHeaders } });
  response.headers.set("Content-Security-Policy", csp);
  return response;
}

export const config = {
  matcher: [
    {
      source:
        "/((?!api/|_next/static|_next/image|icons/|favicon.ico|icon.svg|apple-icon.png|opengraph-image|twitter-image|manifest.webmanifest|sw.js|offline.html|robots.txt|sitemap.xml).*)",
      missing: [
        { type: "header", key: "next-router-prefetch" },
        { type: "header", key: "purpose", value: "prefetch" },
      ],
    },
  ],
};

import type { NextConfig } from "next";

import { REDIRECTS } from "./lib/redirects";

/**
 * One origin, on purpose.
 *
 * Everything under /api is rewritten to the FastAPI application, so the
 * browser only ever sees this host. That is what keeps the existing session
 * cookie working: it is HttpOnly and SameSite=Lax, and both of those stop
 * being useful the moment the frontend talks to a different origin.
 *
 * The consequences are worth stating because they are the whole reason for
 * the arrangement:
 *
 *   - No CORS configuration anywhere, so no `allow_credentials` paired with a
 *     permissive origin, which is the usual way this goes wrong.
 *   - No bearer token is minted, stored in localStorage or shipped to
 *     JavaScript. A cross-site scripting bug cannot read an HttpOnly cookie.
 *   - Nothing about the backend's auth had to change to support a new
 *     frontend.
 *
 * In production a reverse proxy does the same thing in front of both
 * services. See docs/migration-audit.md.
 */
const BACKEND = process.env.BACKEND_ORIGIN ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  // The scaffold wires Tailwind 4 through a Turbopack loader. Dropping this
  // when the rewrites were added left `@import "tailwindcss"` unresolved and
  // `@theme` unprocessed: the build still succeeded and shipped 1.4 KB of raw
  // custom properties with not one utility class generated. A CSS build that
  // fails silently is worth a comment.
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  // A rewrite is a proxy, and a proxy has a patience. The default is 30
  // seconds, which competitor discovery exceeded on 2026-12-09: Gemini took
  // 54 seconds to fail and Groq seven more to answer, the backend stored
  // four suggestions, and the browser had already been told the call
  // failed. The page now also recovers from that (see onboarding), but the
  // proxy should not be the thing that decides a model call was too slow
  // when the backend's own timeout is 90 seconds.
  experimental: {
    proxyTimeout: 120_000,
  },
  // The dev server only trusts the hostname it was started with, which is
  // `localhost`. Opened as http://127.0.0.1:3000 the page itself renders,
  // but every /_next/* request -- the hot-reload socket included -- comes
  // back 403, so the console fills with failed WebSocket handshakes and edits
  // stop refreshing. The backend is addressed as 127.0.0.1 everywhere else in
  // this project, so a developer typing that out of habit should not be
  // punished for it. Development only; `next start` ignores this.
  allowedDevOrigins: ["127.0.0.1"],
  typescript: {
    // A type error is a build failure. The brief asks for strict TypeScript
    // and an escape hatch here would quietly make that untrue.
    ignoreBuildErrors: false,
  },
  // The `X-Powered-By: Next.js` header names the framework and its version
  // class to anyone who asks, which helps nobody who should be asking.
  poweredByHeader: false,
  // A self-contained build in .next/standalone: the server, the pages and
  // only the node_modules they import. It is what the Dockerfile copies,
  // and it is a fifth the size of shipping the whole install.
  output: "standalone",
  // The same headers the API sends, on the pages this server serves. No
  // framing, no sniffing, a referrer cut to the origin, and a window that
  // no other origin can hold a handle to. The content-security policy is
  // not here: it carries a per-request nonce, and a fixed header cannot,
  // so it is set by `proxy.ts`. HSTS only in production, where there is a
  // certificate to insist on; on localhost it would strand the browser on
  // https. The reverse proxy in front of this should send it too, and two
  // copies agree.
  async headers() {
    const production = process.env.NODE_ENV === "production";
    return [
      {
        source: "/(.*)",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
          { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
          ...(production
            ? [{ key: "Strict-Transport-Security", value: "max-age=31536000; includeSubDomains" }]
            : []),
        ],
      },
    ];
  },
  // The addresses pages had before the UI rebuild put them under six
  // destinations. Permanent, and the query string travels: a bookmarked
  // filtered feed or a dated report keeps its filters. The table lives in
  // lib/redirects.ts so a test can hold every destination to a page.
  async redirects() {
    return REDIRECTS.map(({ from, to }) => ({ source: from, destination: to, permanent: true }));
  },
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${BACKEND}/api/:path*` },

      // The two pages a reader reaches from inside an email: no session, on
      // a device they have never used, possibly long after it was sent. The
      // signed token in the link is the whole of the authentication, so
      // these cannot live behind the app's sign-in and are served by the
      // Python application.
      //
      // /unsubscribe was never in this list, which was a gap rather than a
      // decision -- it only ever worked because APP_BASE_URL points at the
      // backend directly in development. On the single production origin it
      // would have 404ed, and one-click unsubscribe failing is the kind of
      // thing mailbox providers hold against a sender. /settings/email was
      // reached incidentally by the `/settings/:path*` rewrite that the
      // settings page replaced, so both are named here now.
      { source: "/unsubscribe", destination: `${BACKEND}/unsubscribe` },
      { source: "/settings/email", destination: `${BACKEND}/settings/email` },
      // That is the whole list now. Sign-in, registration, sign-out,
      // onboarding and settings were all rewritten to the Jinja application
      // while they were being ported; each line came out as its Next page
      // landed, and the last of them went with the settings forms.
      //
      // Every page is served by Next and every request for data goes to
      // /api/v1. The session cookie never changed through any of it — same
      // name, same signature, same row — which is why the admin portal, the
      // one part still rendered by Jinja, works beside this untouched.
    ];
  },
};

export default nextConfig;

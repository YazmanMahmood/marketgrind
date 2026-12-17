# MarketGrind — the frontend

The customer-facing pages: every screen a reader sees after signing in, the
sign-in and registration pages, the landing page and the two policies. Next.js
16 (App Router), React 19, Tailwind 4, TanStack Query, ECharts. TypeScript is
strict and a type error fails the build.

The Python application in the parent directory is the only thing this talks
to, over `/api/v1`, on the same origin: `next.config.ts` rewrites `/api/*` to
it in development, and the reverse proxy does the same in production (see
`../docs/deployment.md`). No bearer token, no CORS, no API key anywhere in
this tree.

## Running it

```
npm install
npm run dev            # http://localhost:3000 — needs the API on :8000
```

## Checks

```
npm run check          # tsc --noEmit, eslint, vitest — under a minute
npm run build          # the production bundle; also run before a deploy
npm audit              # known vulnerabilities
```

`npm test` runs the component suite alone (`npm run test:watch` to keep it
running). The suite is jsdom, not a browser; what it guards is what a page
shows when a figure is missing, what it does with an error, whether a form
loses work, and — since the production-readiness pass — that every private
page is `noindex`, that every public page is in the sitemap, and that the
content-security policy never allows an inline script by anything but its
nonce.

## Environment

| Variable | Read when | What it is |
|---|---|---|
| `NEXT_PUBLIC_SITE_URL` | build | The public origin, no trailing slash. Canonical URLs, the sitemap, `robots.txt` and the social card are written from it. Defaults to `http://localhost:3000`. |
| `NEXT_PUBLIC_CONTACT_EMAIL` | build | The address the privacy policy and terms name. |
| `BACKEND_ORIGIN` | start | Where `/api/*` is rewritten to. Defaults to `http://127.0.0.1:8000`; Docker sets it to the app service. |

The root `.env.example` documents all three beside the backend's settings.

## Where things are

| | |
|---|---|
| `app/page.tsx` | The landing page. Redirects to the overview when a session cookie is present. |
| `app/(auth)/` | Sign in and register. Each has a `layout.tsx` carrying only its metadata, because the pages are client components. |
| `app/(app)/` | Everything behind the sign-in. The layout is `noindex`; `components/app-gate.tsx` asks `/api/v1/me` and bounces a 401. |
| `app/privacy`, `app/terms` | The policies, written from what the code does. Not reviewed by a lawyer. |
| `app/not-found.tsx`, `app/error.tsx`, `app/global-error.tsx`, `app/(app)/error.tsx` | The 404 and the error boundaries. None of them shows an exception's message. |
| `app/robots.ts`, `app/sitemap.ts`, `app/manifest.ts` | What a crawler and a phone are told. All three read `lib/site.ts`. |
| `proxy.ts` | The content-security policy, with a per-request nonce. |
| `lib/api.ts` | The one place the backend is called. |
| `lib/nav.ts` | The sidebar, and therefore the page titles (`lib/page-title.ts`). |
| `components/ui/primitives.tsx` | The handful of pieces every page is built from. |
| `components/charts.tsx` | ECharts, loaded on first use, themed from the stylesheet's variables, described to screen readers. |

## Deploying

`Dockerfile` builds a standalone server; `../docker-compose.yml` runs it as
the `web` service on the loopback behind the reverse proxy. The whole
procedure, including the proxy configuration and what to verify afterwards,
is in `../docs/deployment.md`.

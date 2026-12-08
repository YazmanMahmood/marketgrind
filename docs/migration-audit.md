# Stage A — audit before the Next.js migration

What exists, what must be preserved, and the three facts that decide how the
migration is shaped.

## 1. There is no API to migrate to

`/health` is the only JSON endpoint in the application. Every other route is
server-rendered Jinja returning HTML or a 303 redirect, and every router is
registered `include_in_schema=False`.

| Router | Prefix | Shape |
|---|---|---|
| `app/users/routes.py` | `/` | HTML pages, form POSTs, 303s |
| `app/admin/routes.py` | `/admin` | HTML pages, form POSTs, 303s |
| `app/web/public.py` | `/` | HTML (marketing, unsubscribe) |
| `app/web/styleguide.py` | `/style-guide` | HTML, non-production only |
| `app/main.py` | `/health` | JSON |

**Consequence:** the largest piece of backend work in this migration is not
adapting an API, it is writing one. The business logic to put behind it
already exists and is tested — `users/feed.py`, `users/overview.py`,
`impact/engine.py`, `competitors/`, `business/assistant.py` — and none of it
should be reimplemented in TypeScript.

## 2. Authentication is a signed cookie over a database session

- Cookie `mg_session`, **HttpOnly**, **SameSite=Lax**, `Secure` in production,
  `max_age` from `SESSION_MAX_AGE_SECONDS`, path `/`.
- The cookie carries a session *id*; the `sessions` table is the authority, so
  signing out and deactivating an account take effect immediately.
- CSRF: a token minted into the session, compared against a form field with
  `hmac.compare_digest`.
- Tenant isolation is enforced per query (`Match.user_id`, `TrackedCompany
  .user_id`, `ImpactEstimate.user_id`), never in the template.

**Consequence — the single most important decision in this migration:** serve
Next.js and FastAPI on **one origin**, with Next rewriting `/api/*` to the
Python app in development and a reverse proxy doing the same in production.

That choice means:
- **No CORS configuration at all**, so no `allow_credentials` with a permissive
  origin, which is the usual way this goes wrong.
- `SameSite=Lax` keeps working, which it would not cross-origin.
- The session cookie stays **HttpOnly** — JavaScript never reads it, so a
  cross-site scripting bug cannot steal a session.
- No bearer token is minted, stored in `localStorage`, or shipped to the
  browser. Nothing new is exposed.

The alternative — a cross-origin SPA with CORS and `credentials: include` —
buys nothing here and widens the attack surface. It is not used.

CSRF for the API: the existing session token is returned by `GET /api/v1/me`
and required in an `X-CSRF-Token` header on every mutating request. Reusing
the existing mechanism rather than inventing a second one means there is one
thing to reason about, and a custom header is itself unforgeable cross-origin.

## 3. What must not be broken

Working functionality, all of it tested, none of which moves to TypeScript:

- **The collection and extraction pipeline** — polite fetching, robots.txt,
  per-source budgets, evidence-checked fact extraction, coverage monitoring.
- **The impact estimator** — `app/impact/`, formula version 2, every figure a
  range with its assumptions. Arithmetic stays in Python.
- **Relevance** — `app/business/industries.py` and the match reasons that make
  a haulier's feed differ from a builder's.
- **Competitor intelligence** — the `SUGGESTED` → `CONFIRMED` path and the
  `NOT NULL` `article_id` that makes a claim impossible without a source.
- **The Groq layer** — one charter, six services, structured output validated
  before storage.
- **709 tests.** They cover Python. They stay green throughout.

The existing Jinja frontend was **not deleted** while this migration ran. It
kept serving the customer pages until each one had a Next replacement, which
is why sign-in went on working from the new frontend before the login form had
been rebuilt.

It has since been retired. The customer templates and their routes are gone;
what remains server-rendered is the admin portal and the two pages a reader
reaches from inside an email -- `/unsubscribe` and `/settings/email` -- which
cannot move behind a sign-in because the reader has no session and the signed
token in the link is the whole of the authentication.

## 4. What the brief changes about existing behaviour

Two deliberate product changes, recorded here so they are not mistaken for
regressions:

1. **Impact is presented as a percentage, not in rupees** (brief §7). The
   estimator already stores both — `impact_low_pct` / `impact_high_pct`
   alongside the PKR columns — so this is a presentation change, not an
   arithmetic one. Percentage *change* and percentage *points* must be
   distinguished in the interface; `app/impact/formulas.py` already keeps them
   apart internally (`Change.relative` versus `Change.points`).
2. **Navigation grows to nineteen sections.** Only those with working
   functionality behind them are built; the rest are not stubbed. A navigation
   item leading nowhere promises a feature and disappoints on every visit.

## 5. Order of work

| Stage | Deliverable |
|---|---|
| A | This document |
| B | `app/api/v1/` typed JSON API; Next.js app, design system, shell, typed client |
| C | Overview, Intelligence Feed, Companies, Competitors against the real API |
| D | Competitor discovery in the new onboarding, with evidence and confirmation |
| E | Verification against real backend data: auth, tenant isolation, responsiveness |

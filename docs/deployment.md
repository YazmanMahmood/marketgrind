# Deploying MarketGrind

One public origin, four processes behind it.

```
                 ┌────────────────────────────────────────────────┐
  https://…  ──► │ reverse proxy (Caddy here; nginx works the same) │
                 └──────┬──────────────────────────┬──────────────┘
                        │ everything else           │ /api/*  /admin*  /static/*
                        ▼                           │ /unsubscribe  /settings/email  /health
                 web  (Next, :3000)                 ▼
                                             app  (FastAPI, :8000)   worker   db (Postgres)
```

The browser only ever sees the proxy's origin. That is what keeps the session
cookie (`HttpOnly`, `SameSite=Lax`, `Secure`) working without CORS, and it is
why nothing in this guide opens a second hostname.

## What has to be true before the first start

1. **`.env` is filled in with `ENVIRONMENT=production`.** The application
   refuses to start in production with an empty `SECRET_KEY`, `GROQ_API_KEY`
   or `ADMIN_ALERT_EMAIL`, or with `EMAIL_PROVIDER=console`. Generate the key:

   ```
   python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```

2. **`APP_BASE_URL` and `NEXT_PUBLIC_SITE_URL` are both the public origin**,
   with no trailing slash — `https://app.example.pk`. The first is what the
   Python application writes into email links; the second is what the Next
   build writes into canonical URLs, the sitemap, `robots.txt` and the social
   card. They are two variables because they are read by two programs at two
   different times (one at runtime, one at build), and they must agree.

3. **`NEXT_PUBLIC_CONTACT_EMAIL`** is an address somebody reads. The privacy
   policy and the terms name it as where a reader writes to have their data
   changed or removed. **`NEXT_PUBLIC_HOST_REGION`** and
   **`NEXT_PUBLIC_EMAIL_PROVIDER_REGION`** are stated on the same page's list
   of processors ("Frankfurt, Germany"; "Brevo (European Union)"); left
   empty, the page says the operator has not stated them, which is honest
   and not what a reader in the EU wants to see.

4. **`USER_AGENT`** names a real contact address. Every site the collector
   reads sees it.

5. **The database has been migrated:**

   ```
   docker compose run --rm app alembic upgrade head
   ```

## Build checks

Run these before every deploy. All four must be clean; the first three take
under a minute, the fourth a few minutes.

```
cd web && npm run check          # tsc --noEmit, eslint, vitest
cd web && npm run build          # the production bundle
pytest                           # the server suite, no database needed
npm audit && pip-audit           # known vulnerabilities in dependencies
```

`npm run build` must be run with `NEXT_PUBLIC_SITE_URL` set (the Dockerfile
takes it as a build argument), or the bundle is built for localhost.

## Starting it

```
docker compose build --build-arg NEXT_PUBLIC_SITE_URL=https://app.example.pk web
docker compose up -d
```

`web`, `app` and `db` publish their ports on the loopback only. The reverse
proxy on the same host is the only thing that reaches them, which is also
why `app` can trust `X-Forwarded-*` headers from anything that connects.

## The reverse proxy

Caddy, because it obtains and renews the certificate itself and sends HSTS
with no further configuration. The equivalent nginx is a `server` block with
`certbot` and the same `location` rules.

```caddyfile
app.example.pk {
    encode zstd gzip

    # Served by the Python application: the JSON API, the admin portal and
    # its static files, the two pages reached from inside an email, and the
    # health check. Everything else is a Next page.
    @backend path /api/* /admin /admin/* /static/* /unsubscribe /settings/email /health
    reverse_proxy @backend 127.0.0.1:8000

    reverse_proxy 127.0.0.1:3000

    header {
        Strict-Transport-Security "max-age=31536000; includeSubDomains"
        -Server
    }
}
```

Both services already send the security headers (`X-Frame-Options`,
`X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`,
`Cross-Origin-Opener-Policy` and a `Content-Security-Policy`); the proxy adds
HSTS and removes its own `Server` banner. Two copies of HSTS agree.

Sending `/api/*` straight to the Python application rather than through
Next's rewrite skips one hop per request. Next's rewrite still exists for
development, where there is no proxy.

## After it is up

- `https://app.example.pk/health` says `"status": "healthy"`.
- `https://app.example.pk/robots.txt` names the sitemap and disallows the
  private tree; `https://app.example.pk/sitemap.xml` lists five public pages
  and every URL in it starts with the public origin.
- `https://app.example.pk/` shows the landing page when signed out and the
  overview when signed in.
- The response headers on any page carry a `Content-Security-Policy` whose
  `script-src` has a `nonce-` and no `'unsafe-inline'`; on `/admin` it is
  `script-src 'self'`, with no CDN host.
- The worker is running (`docker compose ps`): without it nothing is
  collected, matched or emailed, and every page stays as it was.

## Secrets

Secrets come from `.env` and nowhere else. `.env` is gitignored. The logger
scrubs every configured secret from log output. The API keys for the model
providers, YouTube and email never leave the Python process; the frontend
holds no key of any kind, and the only values it bakes in at build time are
the public origin and the contact address.

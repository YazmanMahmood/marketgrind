"""The JSON API the Next.js application talks to.

Everything here is a thin typed surface over logic that already exists and is
already tested: `users/feed.py`, `users/overview.py`, `impact/engine.py`,
`competitors/`, `business/assistant.py`. No business rule is implemented in
this package, and none is reimplemented in TypeScript on the other side of it.
A route here gathers, serialises and returns.

Two rules hold throughout:

**Same origin, so the session cookie keeps working.** Next rewrites `/api/*`
to this application, so the browser sees one origin. There is no CORS
configuration, no bearer token, nothing in `localStorage`, and the session
cookie stays HttpOnly -- JavaScript cannot read it, so a cross-site scripting
bug cannot steal a session. See `docs/migration-audit.md`.

**Tenant isolation is per query.** Every route takes the authenticated user
and every query filters on their id. There is no code path that assembles a
response for one user from another's rows, and `tests/test_api.py` asserts it
for the routes where it would hurt most.
"""

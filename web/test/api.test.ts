import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, api, setCsrfToken } from "@/lib/api";

/**
 * The one place this application talks to the backend.
 *
 * Everything here is about telling things apart. A signed-out user is not an
 * error to render. A stale CSRF token is not a failed save. A field error is
 * not a page-level message. The client gets these wrong silently — a 401
 * shown as "something went wrong" looks like a bug in the backend rather
 * than a session that has ended — so they are worth pinning.
 */

function respond(status: number, body: unknown, ok = status < 400) {
  return {
    ok,
    status,
    statusText: `status ${status}`,
    json: async () => body,
  } as Response;
}

let fetchMock: ReturnType<typeof vi.fn>;

beforeEach(() => {
  fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  // The module caches the token for the session. Each test starts without
  // one, or the second test inherits the first one's.
  setCsrfToken(null);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("telling a signed-out user from an error", () => {
  it("marks a 401 as unauthorised and nothing else", async () => {
    fetchMock.mockResolvedValue(respond(401, { detail: "Not signed in." }));

    const failure = await api.me().catch((error) => error);

    expect(failure).toBeInstanceOf(ApiError);
    expect(failure.isUnauthorised).toBe(true);
    expect(failure.isForbidden).toBe(false);
    expect(failure.message).toBe("Not signed in.");
  });

  it("marks a 403 as forbidden, which a reload fixes", async () => {
    fetchMock.mockResolvedValue(respond(403, { detail: "Missing or stale CSRF token." }));

    const failure = await api.me().catch((error) => error);

    expect(failure.isForbidden).toBe(true);
    expect(failure.isUnauthorised).toBe(false);
  });
});

describe("the three shapes an error body arrives in", () => {
  it("reads a plain sentence", async () => {
    fetchMock.mockResolvedValue(respond(404, { detail: "No such company." }));

    const failure = await api.me().catch((error) => error);

    expect(failure.message).toBe("No such company.");
    expect(failure.fields).toBeUndefined();
  });

  it("reads a message per field, and keeps them apart from the sentence", async () => {
    // Registration answers this way. A form that says "something was wrong"
    // sends the reader hunting for it.
    fetchMock.mockResolvedValue(
      respond(422, {
        detail: {
          message: "That form needs another look.",
          fields: { email: "That does not look like an email address." },
        },
      })
    );

    const failure = await api
      .register({ fullName: "A", email: "nope", password: "x" })
      .catch((error) => error);

    expect(failure.message).toBe("That form needs another look.");
    expect(failure.fields.email).toContain("email address");
  });

  it("reads FastAPI's own validation list without crashing on it", async () => {
    // A reader should never see one of these — it means a bound the browser
    // should have caught first — but handing them "[object Object]" is how
    // a debuggable failure becomes an undebuggable one.
    fetchMock.mockResolvedValue(
      respond(422, { detail: [{ loc: ["body", "email"], msg: "field required" }] })
    );

    const failure = await api.me().catch((error) => error);

    expect(failure.message).toBe("field required");
  });

  it("falls back to the status when the body is not JSON at all", async () => {
    // Something upstream of the API answered: a proxy, or an error page.
    fetchMock.mockResolvedValue({
      ok: false,
      status: 502,
      statusText: "Bad Gateway",
      json: async () => {
        throw new Error("not JSON");
      },
    } as unknown as Response);

    const failure = await api.me().catch((error) => error);

    expect(failure.status).toBe(502);
    expect(failure.message).toBe("Bad Gateway");
  });
});

describe("the session cookie and the CSRF token", () => {
  it("sends the cookie on every request and never a bearer token", async () => {
    fetchMock.mockResolvedValue(respond(200, { id: 1, csrfToken: "t" }));

    await api.me();

    const [, init] = fetchMock.mock.calls[0];
    expect(init.credentials).toBe("same-origin");
    // The cookie is HttpOnly. Nothing here can read it and nothing needs to,
    // which is what stops a scripting bug walking off with a session.
    expect(JSON.stringify(init.headers ?? {})).not.toMatch(/authorization|bearer/i);
  });

  it("puts the token in a header on a mutation, fetching it once", async () => {
    fetchMock
      .mockResolvedValueOnce(respond(200, { id: 1, csrfToken: "the-token" }))
      .mockResolvedValue(respond(200, { ok: true, message: "" }));

    await api.saveInterests({ topics: [], cities: [] });
    await api.saveInterests({ topics: [], cities: [] });

    expect(fetchMock.mock.calls[0][0]).toBe("/api/v1/me");
    expect(fetchMock.mock.calls[1][1].headers["X-CSRF-Token"]).toBe("the-token");
    // Three calls, not four: /me once, then both saves. Fetching the token
    // before every mutation would double the request count for nothing.
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it("does not ask /me for a token before signing in", async () => {
    // There is no session yet to hold one, so /me would answer 401 to
    // exactly the person trying to sign in.
    fetchMock.mockResolvedValue(
      respond(200, { ok: true, csrfToken: "fresh", next: "/overview" })
    );

    await api.signIn("someone@example.com", "a password");

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][0]).toBe("/api/v1/auth/login");
  });

  it("takes the token from the sign-in response rather than asking again", async () => {
    fetchMock
      .mockResolvedValueOnce(
        respond(200, { ok: true, csrfToken: "from-sign-in", next: "/overview" })
      )
      .mockResolvedValue(respond(200, { ok: true, message: "" }));

    await api.signIn("someone@example.com", "a password");
    await api.saveInterests({ topics: [], cities: [] });

    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(fetchMock.mock.calls[1][1].headers["X-CSRF-Token"]).toBe("from-sign-in");
  });

  it("forgets the token after signing out", async () => {
    fetchMock
      .mockResolvedValueOnce(
        respond(200, { ok: true, csrfToken: "doomed", next: "/overview" })
      )
      .mockResolvedValueOnce(respond(200, { ok: true, message: "Signed out." }))
      .mockResolvedValueOnce(respond(200, { id: 1, csrfToken: "a-new-one" }))
      .mockResolvedValue(respond(200, { ok: true, message: "" }));

    await api.signIn("someone@example.com", "a password");
    await api.signOut();
    await api.saveInterests({ topics: [], cities: [] });

    // The token belonged to a session that no longer exists. Reusing it
    // would fail every mutation until somebody reloaded the page.
    const headers = fetchMock.mock.calls.at(-1)![1].headers;
    expect(headers["X-CSRF-Token"]).toBe("a-new-one");
  });

  it("drops a token the server has rejected so the next try re-reads it", async () => {
    fetchMock
      .mockResolvedValueOnce(respond(200, { id: 1, csrfToken: "stale" }))
      .mockResolvedValueOnce(respond(403, { detail: "Missing or stale CSRF token." }))
      .mockResolvedValueOnce(respond(200, { id: 1, csrfToken: "current" }))
      .mockResolvedValue(respond(200, { ok: true, message: "" }));

    await api.saveInterests({ topics: [], cities: [] }).catch(() => undefined);
    await api.saveInterests({ topics: [], cities: [] });

    const headers = fetchMock.mock.calls.at(-1)![1].headers;
    expect(headers["X-CSRF-Token"]).toBe("current");
  });
});

describe("where a sign-in lands", () => {
  it("goes where the server said, not where the caller asked", async () => {
    // `next` is a request from the browser, not a decision by it: an
    // unchecked one is a phishing tool, and only the server knows whether
    // onboarding is finished.
    fetchMock.mockResolvedValue(
      respond(200, { ok: true, csrfToken: "t", next: "/onboarding" })
    );

    const started = await api.signIn("a@b.com", "password", "/feed");

    expect(started.next).toBe("/onboarding");
    expect(JSON.parse(fetchMock.mock.calls[0][1].body).next).toBe("/feed");
  });
});

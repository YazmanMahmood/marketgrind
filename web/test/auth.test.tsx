import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import LoginPage from "@/app/(auth)/login/page";
import RegisterPage from "@/app/(auth)/register/page";

/**
 * Signing in and signing up.
 *
 * Two rules worth holding onto, both of which a well-meaning change could
 * undo without anybody noticing:
 *
 * A refused sign-in says one thing. The server deliberately does not
 * distinguish a wrong password from an address with no account behind it,
 * and a page that helpfully added "no such account" would hand back exactly
 * the enumeration the server went to trouble to deny.
 *
 * A refused registration says several things, each under its own field.
 * The server already knows which input it objected to, and a single
 * page-level sentence makes the reader hunt for it.
 */

const searchParams = new URLSearchParams();

vi.mock("next/navigation", () => ({
  useSearchParams: () => searchParams,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

let fetchMock: ReturnType<typeof vi.fn>;
let assign: ReturnType<typeof vi.fn>;

function respond(status: number, body: unknown) {
  return {
    ok: status < 400,
    status,
    statusText: `status ${status}`,
    json: async () => body,
  } as Response;
}

function renderPage(page: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(<QueryClientProvider client={client}>{page}</QueryClientProvider>);
}

beforeEach(() => {
  fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);

  // The pages navigate with a full page load on purpose: the session has
  // just changed and everything the tab holds belongs to the old one.
  assign = vi.fn();
  Object.defineProperty(window, "location", {
    configurable: true,
    value: { ...window.location, assign },
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("signing in", () => {
  it("says the same thing however the details were wrong", async () => {
    const user = userEvent.setup();
    fetchMock.mockResolvedValue(
      respond(401, { detail: "Those details were not accepted." })
    );
    renderPage(<LoginPage />);

    await user.type(await screen.findByLabelText("Email"), "someone@example.com");
    await user.type(screen.getByLabelText("Password"), "wrong");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    const message = await screen.findByRole("alert");
    expect(message).toHaveTextContent("Those details were not accepted.");
    // Anything narrower than that would confirm which half was right.
    expect(message.textContent).not.toMatch(/no such account|wrong password|not found/i);
  });

  it("goes where the server said to go", async () => {
    const user = userEvent.setup();
    fetchMock.mockResolvedValue(
      respond(200, { ok: true, csrfToken: "t", next: "/onboarding" })
    );
    renderPage(<LoginPage />);

    await user.type(await screen.findByLabelText("Email"), "someone@example.com");
    await user.type(screen.getByLabelText("Password"), "a real password");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    // Not /overview, and not wherever `next` asked for: only the server
    // knows whether this account has finished onboarding.
    await waitFor(() => expect(assign).toHaveBeenCalledWith("/onboarding"));
  });

  it("does not leave the page when the sign-in was refused", async () => {
    const user = userEvent.setup();
    fetchMock.mockResolvedValue(
      respond(401, { detail: "Those details were not accepted." })
    );
    renderPage(<LoginPage />);

    await user.type(await screen.findByLabelText("Email"), "someone@example.com");
    await user.type(screen.getByLabelText("Password"), "wrong");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    await screen.findByRole("alert");
    expect(assign).not.toHaveBeenCalled();
  });
});

describe("creating an account", () => {
  it("puts each complaint under the field it belongs to", async () => {
    const user = userEvent.setup();
    fetchMock.mockResolvedValue(
      respond(422, {
        detail: {
          message: "That form needs another look.",
          fields: {
            email: "There is already an account with this address. Sign in instead.",
          },
        },
      })
    );
    renderPage(<RegisterPage />);

    await user.type(await screen.findByLabelText(/^Your name/), "Someone");
    await user.type(screen.getByLabelText(/^Email/), "taken@company.pk");
    await user.type(screen.getByLabelText(/^Password/), "a long password");
    await user.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByText(/already an account/i)).toBeInTheDocument();
    // The field itself is marked, so the message is not just floating text.
    await waitFor(() =>
      expect(screen.getByLabelText(/^Email/)).toHaveAttribute("aria-invalid", "true")
    );
  });

  it("does not also shout the generic sentence over the top", async () => {
    // Repeating "that form needs another look" above a highlighted field
    // tells the reader nothing they cannot already see.
    const user = userEvent.setup();
    // A well-formed address the server refuses. "nope" would not do: the
    // input is type="email", so the browser -- and jsdom -- refuses to
    // submit it at all, and the request this test is about never happens.
    fetchMock.mockResolvedValue(
      respond(422, {
        detail: {
          message: "That form needs another look.",
          fields: {
            email: "There is already an account with this address. Sign in instead.",
          },
        },
      })
    );
    renderPage(<RegisterPage />);

    await user.type(await screen.findByLabelText(/^Your name/), "Someone");
    await user.type(screen.getByLabelText(/^Email/), "taken@company.pk");
    await user.type(screen.getByLabelText(/^Password/), "a long password");
    await user.click(screen.getByRole("button", { name: "Create account" }));

    await screen.findByText(/already an account/i);
    expect(screen.queryByText("That form needs another look.")).not.toBeInTheDocument();
  });

  it("shows a page-level message when the failure belongs to no field", async () => {
    const user = userEvent.setup();
    fetchMock.mockResolvedValue(respond(503, { detail: "We are not taking sign-ups." }));
    renderPage(<RegisterPage />);

    await user.type(await screen.findByLabelText(/^Your name/), "Someone");
    await user.type(screen.getByLabelText(/^Email/), "someone@company.pk");
    await user.type(screen.getByLabelText(/^Password/), "a long password");
    await user.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("not taking sign-ups");
  });
});

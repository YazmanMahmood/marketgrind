import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SettingsForms } from "@/components/settings-forms";
import type { Settings } from "@/lib/types";

/**
 * The settings page.
 *
 * Seven forms on one screen, saved one at a time. The rule that earns a test
 * is the one that is invisible when it works and silent when it breaks: a
 * card must not lose what somebody has typed into another card.
 *
 * The short way to write this page is a `useEffect` per card syncing its
 * draft from props. It looks harmless. But saving any card refetches the
 * whole settings query, every card is watching it, and so every other card
 * silently resets — losing a half-filled cost profile with no error, no
 * warning and nothing in the console. That is the failure these tests are
 * here for, and it is why the page adopts the server's values only after its
 * own save.
 */

const SETTINGS: Settings = {
  email: {
    digestEnabled: true,
    immediateAlertsEnabled: true,
    digestHour: 8,
    suppressedReason: null,
    timezone: "Asia/Karachi",
    timezoneLabel: "Asia/Karachi (PKT)",
    timezoneChoices: ["Asia/Karachi"],
  },
  interests: {
    topics: [
      { value: "fuel", label: "Fuel" },
      { value: "tax", label: "Tax" },
    ],
    chosenTopics: ["fuel"],
    commonCities: ["Karachi", "Lahore"],
    chosenCities: ["Karachi"],
  },
  business: {
    fullName: "Someone",
    companyName: "A Mill",
    phone: null,
    industry: "textiles",
    size: "small",
    revenueRange: "undisclosed",
    mainProducts: "Yarn",
    mainMaterials: "Cotton",
    country: "PK",
    markets: ["AE"],
    marketChoices: [
      { value: "SA", label: "Saudi Arabia" },
      { value: "AE", label: "United Arab Emirates" },
    ],
  },
  costs: {
    pctRawMaterials: 40,
    pctFuelTransport: 10,
    pctEnergy: 15,
    pctLabour: 25,
    pctOther: 5,
    pctImportedMaterials: 30,
    pctUsdExposure: 20,
    monthlyRevenue: null,
    borrowings: null,
    hasForeignDebt: false,
    currency: "PKR",
  },
  industries: [{ value: "textiles", label: "Textiles" }],
  sizes: [{ value: "small", label: "Small" }],
  revenueRanges: [{ value: "undisclosed", label: "Rather not say" }],
  sessions: [
    {
      id: "this-one",
      createdAt: "2026-12-01T09:00:00Z",
      lastSeenAt: "2026-12-08T09:00:00Z",
      ipAddress: "203.0.113.4",
      userAgent: "A browser",
      current: true,
    },
  ],
  brief: null,
  briefAvailable: false,
};

let fetchMock: ReturnType<typeof vi.fn>;

function jsonResponse(body: unknown) {
  return { ok: true, status: 200, statusText: "OK", json: async () => body } as Response;
}

/** Answers whatever the page asks for, and records the saves. */
function backend(settings: Settings = SETTINGS) {
  const saved: { path: string; body: unknown }[] = [];

  fetchMock.mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method === "POST") {
      saved.push({ path, body: init.body ? JSON.parse(init.body as string) : null });
      return jsonResponse({ ok: true, message: "Saved." });
    }
    if (path === "/api/v1/me") return jsonResponse({ id: 1, csrfToken: "token" });
    return jsonResponse(settings);
  });

  return saved;
}

function renderPage() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      {/* All three routes' worth of cards at once: the rule under test is
          that a card never loses what was typed into another, and the
          cards are the same components whichever route draws them. */}
      <SettingsForms section="profile" />
      <SettingsForms section="email" />
      <SettingsForms section="account" />
    </QueryClientProvider>
  );
  return client;
}

/**
 * The card with this heading, so a query cannot drift into another form.
 *
 * Async because the page renders a skeleton until `/api/v1/settings`
 * answers, and a synchronous query would find the skeleton and report a
 * missing heading rather than a slow one.
 */
async function card(title: string): Promise<HTMLElement> {
  const heading = await screen.findByRole("heading", { name: title });
  return heading.closest("section") as HTMLElement;
}

beforeEach(() => {
  fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("saving one form", () => {
  it("does not lose what was typed into another one", async () => {
    const user = userEvent.setup();
    const saved = backend();
    renderPage();

    const business = await screen.findByLabelText("Company");

    // Type into one card and leave it unsaved, as somebody filling the page
    // in from top to bottom would.
    await user.clear(business);
    await user.type(business, "A Different Mill");

    // Save a different card entirely.
    const emailCard = await card("Email");
    await user.click(within(emailCard).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(saved).toHaveLength(1));

    // The refetch that follows must not reach into the card nobody saved.
    await waitFor(() =>
      expect(screen.getByDisplayValue("A Different Mill")).toBeInTheDocument()
    );
  });

  it("sends only that form's own fields", async () => {
    const user = userEvent.setup();
    const saved = backend();
    renderPage();

    await screen.findByLabelText("Company");
    await user.click(within(await card("Email")).getByRole("button", { name: "Save" }));

    await waitFor(() => expect(saved).toHaveLength(1));
    expect(saved[0].path).toBe("/api/v1/settings/email");
    // Seven routes rather than one PUT, so that saving email cannot carry a
    // stale copy of the business profile along with it.
    expect(saved[0].body).toEqual({
      digestEnabled: true,
      immediateAlertsEnabled: true,
      digestHour: 8,
      digestFrequency: "daily",
      digestWeekday: 0,
      setQuiet: true,
      quietStart: null,
      quietEnd: null,
    });
  });

  it("takes back what the server stored rather than trusting the draft", async () => {
    const user = userEvent.setup();
    const saved: { path: string; body: unknown }[] = [];

    // The server clamps a percentage to its CHECK constraint. A page that
    // kept its own draft would go on showing a number the database does not
    // hold, and the reader would never know which one was real.
    fetchMock.mockImplementation(async (path: string, init?: RequestInit) => {
      if (init?.method === "POST") {
        saved.push({ path, body: JSON.parse(init.body as string) });
        return jsonResponse({ ok: true, message: "Saved." });
      }
      if (path === "/api/v1/me") return jsonResponse({ id: 1, csrfToken: "token" });
      const clamped = saved.length
        ? { ...SETTINGS, costs: { ...SETTINGS.costs, pctEnergy: 100 } }
        : SETTINGS;
      return jsonResponse(clamped);
    });

    renderPage();
    const costs = await card("Your costs");
    const energy = await within(costs).findByLabelText("Energy (%)");

    await user.clear(energy);
    await user.type(energy, "500");
    await user.click(within(costs).getByRole("button", { name: "Save" }));

    await waitFor(() => expect(saved).toHaveLength(1));
    await waitFor(() =>
      expect(within(costs).getByDisplayValue("100")).toBeInTheDocument()
    );
  });
});

describe("what a save leaves stale", () => {
  it("marks the pages that match against the profile stale after saving it", async () => {
    // Saving the business re-matches the reader on the server. The feed,
    // the overview and the monitoring page all hold the old answer for a
    // minute and none refetches on focus, so a save that only re-read the
    // settings left a reader who changed their industry looking at the
    // old industry's news.
    const user = userEvent.setup();
    const saved = backend();
    const client = renderPage();
    const invalidate = vi.spyOn(client, "invalidateQueries");

    await screen.findByLabelText("Company");
    await user.click(within(await card("Your business")).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(saved).toHaveLength(1));

    await waitFor(() => {
      const keys = invalidate.mock.calls.map(([filters]) => filters?.queryKey);
      expect(keys).toContainEqual(["feed"]);
      expect(keys).toContainEqual(["overview"]);
      expect(keys).toContainEqual(["monitoring"]);
      expect(keys).toContainEqual(["me"]);
    });
  });
});

describe("every field says what it is", () => {
  it("gives each input and select an accessible name", async () => {
    // The field wrapper used to be a span above the box, which looks like
    // a label and is not one: a screen reader read every box on the page
    // as "edit text", and a test could only find a field by guessing its
    // current value. Walked rather than listed, so a new field cannot
    // arrive without a name.
    backend();
    renderPage();
    await screen.findByLabelText("Company");

    const controls = Array.from(document.querySelectorAll("input, select, textarea"));
    expect(controls.length).toBeGreaterThan(15);
    for (const control of controls) {
      expect(control, `${control.outerHTML} has no name`).toHaveAccessibleName();
    }
  });

  it("ties the hint to the field it explains", async () => {
    backend();
    renderPage();

    const revenue = await screen.findByLabelText("Monthly revenue (PKR)");
    expect(revenue).toHaveAccessibleDescription(/not zero/);
  });
});

describe("what the page says about email", () => {
  it("explains that a bounced address is not fixed by ticking a box", async () => {
    // "Unsubscribed" is the reader's own decision and this form takes it
    // back. "Bounced" is the address being broken, and the server will not
    // clear it — so offering the tick box with no explanation would be a
    // control that silently does nothing.
    backend({
      ...SETTINGS,
      email: { ...SETTINGS.email, suppressedReason: "bounced" },
    });
    renderPage();

    expect(await screen.findByText(/bounced/i)).toBeInTheDocument();
  });

  it("says nothing of the sort when email is working", async () => {
    backend();
    renderPage();

    await screen.findByLabelText("Company");
    expect(screen.queryByText(/bounced/i)).not.toBeInTheDocument();
  });
});

describe("the cost profile", () => {
  it("reports a mix that does not add up without refusing to save it", async () => {
    // The estimator names any shortfall in its assumptions. A form that
    // refuses until the figures total exactly a hundred is a form people
    // abandon halfway, with nothing saved at all.
    const user = userEvent.setup();
    const saved = backend();
    renderPage();

    const costs = await card("Your costs");
    const energy = await within(costs).findByLabelText("Energy (%)");

    // 40 + 10 + 15 + 25 + 5. Already short of a hundred, and already saveable.
    expect(within(costs).getByText(/95%/)).toBeInTheDocument();

    await user.clear(energy);
    expect(within(costs).getByText(/80%/)).toBeInTheDocument();

    await user.click(within(costs).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(saved).toHaveLength(1));
  });

  it("keeps an empty money box as nothing-known rather than zero", async () => {
    // Null and zero produce different estimates. "We have not asked you what
    // you owe" is not "you owe nothing", and the estimator says which it is
    // looking at — so the page must not quietly turn one into the other.
    const user = userEvent.setup();
    const saved = backend();
    renderPage();

    const costs = await card("Your costs");
    await within(costs).findByLabelText("Energy (%)");
    await user.click(within(costs).getByRole("button", { name: "Save" }));

    await waitFor(() => expect(saved).toHaveLength(1));
    const body = saved[0].body as Record<string, unknown>;
    expect(body.monthlyRevenue).toBeNull();
    expect(body.borrowings).toBeNull();
  });
});

describe("where you are signed in", () => {
  it("marks the session you are reading from", async () => {
    // Without it the list is a row of near-identical lines and no way to
    // tell which one you would be ending.
    backend();
    renderPage();

    expect(await screen.findByText("This one")).toBeInTheDocument();
  });

  it("does not offer to end other sessions when there are none", async () => {
    backend();
    renderPage();

    const sessions = await card("Where you are signed in");
    await within(sessions).findByText("This one");
    expect(within(sessions).getByText(/nothing else is signed in/i)).toBeInTheDocument();
  });
});

describe("deleting the account", () => {
  let assign: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    // A full page load on purpose: the tab belongs to an account that no
    // longer exists.
    assign = vi.fn();
    Object.defineProperty(window, "location", {
      configurable: true,
      value: { ...window.location, assign },
    });
  });

  it("will not go until the password is typed and the box is ticked", async () => {
    const user = userEvent.setup();
    const saved = backend();
    renderPage();

    const section = await card("Delete this account");
    const button = within(section).getByRole("button", { name: /delete my account/i });
    expect(button).toBeDisabled();

    await user.type(within(section).getByLabelText("Your password"), "the real password");
    expect(button).toBeDisabled();

    await user.click(within(section).getByRole("checkbox"));
    expect(button).toBeEnabled();
    expect(saved.filter((call) => call.path.endsWith("/account/delete"))).toHaveLength(0);
  });

  it("sends the password, then leaves for the front page", async () => {
    const user = userEvent.setup();
    const saved = backend();
    renderPage();

    const section = await card("Delete this account");
    await user.type(within(section).getByLabelText("Your password"), "the real password");
    await user.click(within(section).getByRole("checkbox"));
    await user.click(within(section).getByRole("button", { name: /delete my account/i }));

    await waitFor(() =>
      expect(saved).toContainEqual({
        path: "/api/v1/settings/account/delete",
        body: { password: "the real password" },
      })
    );
    await waitFor(() => expect(assign).toHaveBeenCalledWith("/"));
  });

  it("shows the server's reason and stays put when refused", async () => {
    const user = userEvent.setup();
    backend();
    fetchMock.mockImplementation(async (path: string, init?: RequestInit) => {
      if (init?.method === "POST") {
        return {
          ok: false,
          status: 403,
          statusText: "Forbidden",
          json: async () => ({ detail: "That is not your password." }),
        } as Response;
      }
      if (path === "/api/v1/me") return jsonResponse({ id: 1, csrfToken: "token" });
      return jsonResponse(SETTINGS);
    });
    renderPage();

    const section = await card("Delete this account");
    await user.type(within(section).getByLabelText("Your password"), "not it");
    await user.click(within(section).getByRole("checkbox"));
    await user.click(within(section).getByRole("button", { name: /delete my account/i }));

    expect(await within(section).findByRole("alert")).toHaveTextContent(
      "That is not your password."
    );
    expect(assign).not.toHaveBeenCalled();
  });
});

describe("markets and the clock", () => {
  it("shows which markets are followed and sends the change as codes", async () => {
    const user = userEvent.setup();
    const saved = backend();
    renderPage();

    const business = await card("Your business");
    const uae = within(business).getByRole("button", { name: "United Arab Emirates" });
    expect(uae).toHaveAttribute("aria-pressed", "true");
    await user.click(within(business).getByRole("button", { name: "Saudi Arabia" }));
    await user.click(within(business).getByRole("button", { name: /^save$/i }));

    await waitFor(() => {
      const call = saved.find((c) => c.path === "/api/v1/settings/business");
      expect(call?.body).toMatchObject({ markets: ["AE", "SA"] });
    });
  });

  it("names the clock the digest hour is read on", async () => {
    backend();
    renderPage();
    const email = await card("Email");
    expect(within(email).getByText(/On your clock: Asia\/Karachi \(PKT\)/)).toBeInTheDocument();
    expect(within(email).getByLabelText("Timezone")).toHaveValue("Asia/Karachi");
  });
});

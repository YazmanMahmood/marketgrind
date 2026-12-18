import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import OnboardingPage from "@/app/(app)/onboarding/page";

/**
 * Onboarding.
 *
 * The first save happens two steps in, as soon as the industry is known,
 * and it is what makes the product start working: the backend re-matches
 * recent articles against the new profile. The shell read `/me` before the
 * form opened and the overview may have been visited on the way in; both
 * are cached for a minute and neither refetches on focus. A save that left
 * them alone would leave the sidebar with no company name and the overview
 * with an empty feed, after the profile that fills both had been stored.
 */

const mocks = vi.hoisted(() => ({
  saveOnboarding: vi.fn(),
  suggestCompetitors: vi.fn(),
  competitors: vi.fn(),
  industries: vi.fn(),
  push: vi.fn(),
}));

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...original,
    api: {
      saveOnboarding: mocks.saveOnboarding,
      suggestCompetitors: mocks.suggestCompetitors,
      competitors: mocks.competitors,
      industries: mocks.industries,
    },
  };
});
vi.mock("next/navigation", () => ({
  usePathname: () => "/onboarding",
  useRouter: () => ({ push: mocks.push, replace: vi.fn() }),
}));

function mount() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <OnboardingPage />
    </QueryClientProvider>
  );
  return client;
}

/** Through the two steps with a required answer, to the first save. */
async function reachTheThirdStep(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText(/your name/i), "Someone");
  await user.click(screen.getByRole("button", { name: /continue/i }));

  await user.type(await screen.findByLabelText(/business name/i), "A Mill");
  // Anchored: "Sub-industry" is on the same step.
  await user.selectOptions(screen.getByLabelText(/^industry/i), "construction");
  // The step says the industry is the one answer it needs, but its schema
  // reads a blank select as "" and refuses it, so these three are answered
  // too. That is a defect of the step, not of this test.
  await user.selectOptions(screen.getByLabelText(/business type/i), "small_business");
  await user.selectOptions(screen.getByLabelText(/country/i), "PK");
  await user.selectOptions(screen.getByLabelText(/^size/i), "small");
  await user.click(screen.getByRole("button", { name: /continue/i }));

  await screen.findByRole("heading", { name: "How you operate" });
}

afterEach(() => {
  vi.clearAllMocks();
});

describe("the first save", () => {
  it("marks the shell's /me and the overview stale once the profile is stored", async () => {
    const user = userEvent.setup();
    mocks.saveOnboarding.mockResolvedValue({ ok: true, message: "Saved." });
    mocks.suggestCompetitors.mockResolvedValue({ ok: true, message: "" });
    mocks.industries.mockResolvedValue([]);
    const client = mount();
    const invalidate = vi.spyOn(client, "invalidateQueries");

    await reachTheThirdStep(user);

    expect(mocks.saveOnboarding).toHaveBeenCalledTimes(1);
    await waitFor(() => {
      const keys = invalidate.mock.calls.map(([filters]) => filters?.queryKey);
      expect(keys).toContainEqual(["me"]);
      expect(keys).toContainEqual(["overview"]);
    });
  });
});

describe("what you buy", () => {
  it("names the box for something else you buy", async () => {
    // The chips above it are labelled by their own text. The free-text box
    // under them had only a placeholder, which is a name until the first
    // character is typed and never a name to a screen reader.
    const user = userEvent.setup();
    mocks.saveOnboarding.mockResolvedValue({ ok: true, message: "Saved." });
    mocks.suggestCompetitors.mockResolvedValue({ ok: true, message: "" });
    mocks.industries.mockResolvedValue([]);
    mount();

    await reachTheThirdStep(user);

    expect(screen.getByLabelText("Something else you buy")).toBeInTheDocument();
  });
});

describe("the preview beside the form", () => {
  it("says its items are examples and follows the industry as it is picked", async () => {
    const user = userEvent.setup();
    mocks.industries.mockResolvedValue([]);
    mount();
    const preview = screen.getByRole("complementary", { name: "Preview of your feed" });
    expect(preview).toHaveTextContent("Examples, not your feed.");

    await user.type(screen.getByLabelText(/your name/i), "Someone");
    await user.click(screen.getByRole("button", { name: /continue/i }));
    await user.selectOptions(await screen.findByLabelText(/^industry/i), "logistics");

    await waitFor(() => expect(preview).toHaveTextContent("Diesel price revised for the next fortnight"));
    expect(preview).toHaveTextContent("in logistics and transportation");
  });

  it("puts the country first on the business step", async () => {
    const user = userEvent.setup();
    mocks.industries.mockResolvedValue([]);
    mount();
    await user.type(screen.getByLabelText(/your name/i), "Someone");
    await user.click(screen.getByRole("button", { name: /continue/i }));
    const country = await screen.findByLabelText(/country/i);
    const name = screen.getByLabelText(/business name/i);
    expect(country.compareDocumentPosition(name) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("never shows a figure in an example", async () => {
    const { SAMPLES, samplesFor } = await import("@/lib/onboarding-samples");
    const all = [...Object.values(SAMPLES).flat(), ...samplesFor(null)];
    for (const item of all) {
      expect(`${item.title} ${item.why}`, item.title).not.toMatch(/[0-9]/);
    }
  });
});

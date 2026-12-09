import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import AppLayout from "@/app/(app)/layout";

/**
 * The gate on everything behind a sign-in.
 *
 * A 401 from `/me` sends the browser to the sign-in page with `next` set,
 * so that signing in returns a reader to the page they actually asked for.
 * "The page they asked for" includes its query string: `/feed?topic=fuel`
 * is a page, not a state, and a shared link to it that came back as the
 * bare feed after signing in would have quietly dropped the filter.
 */

const mocks = vi.hoisted(() => ({
  me: vi.fn(),
  replace: vi.fn(),
}));

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return { ...original, api: { me: mocks.me } };
});
vi.mock("next/navigation", () => ({
  usePathname: () => "/feed",
  useRouter: () => ({ push: vi.fn(), replace: mocks.replace }),
}));

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <AppLayout>
        <p>the page</p>
      </AppLayout>
    </QueryClientProvider>
  );
}

afterEach(() => {
  vi.clearAllMocks();
  window.history.replaceState({}, "", "/");
});

describe("sending somebody to sign in", () => {
  it("keeps the query string in where they come back to", async () => {
    const { ApiError } = await import("@/lib/api");
    mocks.me.mockRejectedValue(new ApiError(401, "Not signed in."));
    window.history.replaceState({}, "", "/feed?topic=fuel&urgency=high");

    mount();

    await waitFor(() =>
      expect(mocks.replace).toHaveBeenCalledWith(
        `/login?next=${encodeURIComponent("/feed?topic=fuel&urgency=high")}`
      )
    );
  });
});

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { QuickAdd } from "@/components/quick-add";

const mocks = vi.hoisted(() => ({ watchFromUrl: vi.fn(), importCompanies: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return { ...original, api: { ...mocks } };
});

afterEach(() => vi.clearAllMocks());

function mount() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
      <QuickAdd />
    </QueryClientProvider>
  );
}

describe("quick add", () => {
  it("adds from a website with the chosen relationship", async () => {
    mocks.watchFromUrl.mockResolvedValue({ id: 1, name: "Lucky Cement" });
    const user = userEvent.setup();
    mount();
    await user.type(screen.getByLabelText("Website"), "lucky-cement.com");
    await user.selectOptions(screen.getByLabelText("They are your"), "supplier");
    await user.click(screen.getByRole("button", { name: "Add from website" }));
    await waitFor(() => expect(mocks.watchFromUrl).toHaveBeenCalledWith("lucky-cement.com", "supplier"));
  });

  it("imports a CSV and says what was skipped and why", async () => {
    mocks.importCompanies.mockResolvedValue({ added: ["A"], updated: [], skipped: [{ line: 3, reason: "no name" }] });
    const user = userEvent.setup();
    mount();
    const file = new File(["name\nA\n,x\n"], "companies.csv", { type: "text/csv" });
    await user.upload(screen.getByLabelText("Import a CSV"), file);
    expect(await screen.findByText("1 added, 0 already watched, 1 skipped.")).toBeInTheDocument();
    expect(screen.getByText("Line 3: no name")).toBeInTheDocument();
    expect(mocks.importCompanies).toHaveBeenCalledWith("name\nA\n,x\n");
  });
});

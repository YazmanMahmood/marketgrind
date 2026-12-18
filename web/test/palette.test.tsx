import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CommandPalette } from "@/components/command-palette";
import { SHORTCUTS, useShortcuts } from "@/lib/shortcuts";

/**
 * The command palette and the keyboard shortcuts.
 *
 * The palette reaches pages from the menu's own table and the reader's
 * companies, prices and feed items from `GET /api/v1/search`; a typed line
 * can be taken to Ask without being asked. The shortcuts must never fire
 * while somebody is typing, which is the bug a single-letter binding is
 * most likely to have.
 */

const mocks = vi.hoisted(() => ({ search: vi.fn(), push: vi.fn() }));

vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return { ...original, api: { search: mocks.search } };
});
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mocks.push, replace: vi.fn() }),
  usePathname: () => "/overview",
}));

function Harness() {
  const [open, setOpen] = useState(true);
  return <CommandPalette open={open} onOpenChange={setOpen} />;
}

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <Harness />
    </QueryClientProvider>
  );
}

afterEach(() => vi.clearAllMocks());

describe("the command palette", () => {
  it("offers the menu's pages before anything is typed", () => {
    mount();
    expect(screen.getByRole("option", { name: /Today/ })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: /Feed/ })).toBeInTheDocument();
  });

  it("finds the reader's own things and offers to take the line to Ask", async () => {
    mocks.search.mockResolvedValue({
      q: "diesel",
      companies: [],
      prices: [{ kind: "price", label: "Diesel", href: "/costs/prices?commodity=diesel", detail: "PKR per litre" }],
      items: [{ kind: "item", label: "Diesel up Rs5", href: "/feed/12", detail: "Dawn" }],
    });
    const user = userEvent.setup();
    mount();
    await user.type(screen.getByRole("combobox"), "diesel");

    expect(await screen.findByRole("option", { name: /Diesel up Rs5/ })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: /^Diesel\s*PKR per litre/ })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Ask: diesel" })).toBeInTheDocument();
    expect(mocks.search).toHaveBeenCalledWith("diesel");
  });

  it("opens the highlighted row with Enter and moves with the arrows", async () => {
    mocks.search.mockResolvedValue({ q: "market", companies: [], prices: [], items: [] });
    const user = userEvent.setup();
    mount();
    await user.type(screen.getByRole("combobox"), "market");
    await user.keyboard("{ArrowDown}{Enter}");
    await waitFor(() => expect(mocks.push).toHaveBeenCalled());
    // The first row is the Market menu item; the second is one of its tabs.
    expect(mocks.push.mock.calls[0][0]).toMatch(/^\/market\//);
  });

  it("sends a question to Ask without asking it", async () => {
    mocks.search.mockResolvedValue({ q: "", companies: [], prices: [], items: [] });
    const user = userEvent.setup();
    mount();
    await user.type(screen.getByRole("combobox"), "what moved cotton");
    await user.click(screen.getByRole("option", { name: "Ask: what moved cotton" }));
    expect(mocks.push).toHaveBeenCalledWith("/ask?q=what%20moved%20cotton");
  });
});

function Bound({ onT, onJ }: { onT: () => void; onJ: () => void }) {
  useShortcuts({ "g t": onT, j: onJ });
  return <input aria-label="field" />;
}

describe("shortcuts", () => {
  it("runs a two-key sequence and a single key", () => {
    const onT = vi.fn();
    const onJ = vi.fn();
    render(<Bound onT={onT} onJ={onJ} />);
    fireEvent.keyDown(window, { key: "g" });
    fireEvent.keyDown(window, { key: "t" });
    fireEvent.keyDown(window, { key: "j" });
    expect(onT).toHaveBeenCalledTimes(1);
    expect(onJ).toHaveBeenCalledTimes(1);
  });

  it("never fires while the reader is typing in a field", () => {
    const onJ = vi.fn();
    render(<Bound onT={vi.fn()} onJ={onJ} />);
    fireEvent.keyDown(screen.getByLabelText("field"), { key: "j" });
    expect(onJ).not.toHaveBeenCalled();
  });

  it("lists every binding the shell and the feed make in the sheet", () => {
    const keys = SHORTCUTS.map((item) => item.keys);
    for (const key of ["Ctrl K", "/", "?", "g t", "g f", "j", "k", "s"]) {
      expect(keys).toContain(key);
    }
  });
});

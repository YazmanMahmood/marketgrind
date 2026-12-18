import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { NotesShare, SharedWithYou, parseTags } from "@/components/notes-share";

/** Team notes, tags, and sharing with a teammate. */

const mocks = vi.hoisted(() => ({
  saveItemNote: vi.fn(),
  teamPeople: vi.fn(),
  share: vi.fn(),
  sharedWithMe: vi.fn(),
  markShareRead: vi.fn(),
}));
vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return { ...original, api: { ...mocks } };
});

function mount(node: React.ReactNode) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>
  );
}

afterEach(() => vi.clearAllMocks());

describe("notes and sharing", () => {
  it("reads tags from a comma list", () => {
    expect(parseTags(" Supplier, follow  up,supplier,, ")).toEqual(["supplier", "follow up"]);
  });

  it("saves the note and tags, and shares with a chosen teammate", async () => {
    mocks.saveItemNote.mockResolvedValue({ note: "Call them", tags: ["supplier"] });
    mocks.teamPeople.mockResolvedValue([{ id: 2, email: "sana@example.com", name: "Sana" }]);
    mocks.share.mockResolvedValue({ ok: true, message: "Shared." });
    const user = userEvent.setup();
    mount(<NotesShare target={{ kind: "item", id: 9 }} />);
    await user.type(screen.getByLabelText("Team note"), "Call them");
    await user.type(screen.getByLabelText("Tags, separated by commas"), "Supplier");
    await user.click(screen.getByRole("button", { name: "Save note" }));
    await waitFor(() => expect(mocks.saveItemNote).toHaveBeenCalledWith(9, "Call them", ["supplier"]));

    await user.click(screen.getByRole("button", { name: "Share with a teammate" }));
    await user.selectOptions(await screen.findByLabelText("Teammate"), "2");
    await user.type(screen.getByLabelText("Comment"), "Worth a look");
    await user.click(screen.getByRole("button", { name: "Share" }));
    await waitFor(() => expect(mocks.share).toHaveBeenCalledWith({ toId: 2, comment: "Worth a look", articleId: 9 }));
  });

  it("says how to invite when there is nobody to share with", async () => {
    mocks.teamPeople.mockResolvedValue([]);
    const user = userEvent.setup();
    mount(<NotesShare target={{ kind: "company", id: 3 }} />);
    await user.click(screen.getByRole("button", { name: "Share with a teammate" }));
    expect(await screen.findByRole("link", { name: "Account and devices" })).toHaveAttribute("href", "/settings/account");
  });

  it("lists what was shared with the reader, with the comment", async () => {
    mocks.sharedWithMe.mockResolvedValue([
      { id: 1, fromEmail: "owner@example.com", title: "Diesel up", href: "/feed/9", comment: "Worth a look", createdAt: new Date().toISOString(), read: false },
    ]);
    mount(<SharedWithYou />);
    expect(await screen.findByRole("link", { name: "Diesel up" })).toHaveAttribute("href", "/feed/9");
    expect(screen.getByText("“Worth a look”")).toBeInTheDocument();
  });
});

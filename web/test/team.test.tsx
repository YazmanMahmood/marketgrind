import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { TeamCard } from "@/components/team-card";

/** The team card: the owner invites by link; a member sees whose business and can leave. */

const mocks = vi.hoisted(() => ({ team: vi.fn(), inviteMember: vi.fn(), removeMember: vi.fn(), leaveTeam: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return { ...original, api: { ...mocks } };
});

function mount() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
      <TeamCard />
    </QueryClientProvider>
  );
}

afterEach(() => vi.clearAllMocks());

describe("the team card", () => {
  it("gives the owner a link to send, not an email sent for them", async () => {
    mocks.team.mockResolvedValue({ ownerEmail: "o@example.com", youAre: "owner", members: [], invites: [], audit: [] });
    mocks.inviteMember.mockResolvedValue({ id: 1, email: "s@example.com", expiresAt: "2026-12-26T00:00:00Z", path: "/join/abc" });
    const user = userEvent.setup();
    mount();
    await user.type(await screen.findByLabelText("Invite by email"), "s@example.com");
    await user.click(screen.getByRole("button", { name: "Make an invitation link" }));
    await waitFor(() => expect(mocks.inviteMember).toHaveBeenCalledWith("s@example.com"));
    expect(await screen.findByLabelText("Invitation link")).toHaveValue(`${window.location.origin}/join/abc`);
  });

  it("tells a member whose business they read, shows the audit log and offers to leave", async () => {
    mocks.team.mockResolvedValue({
      ownerEmail: "o@example.com", youAre: "member",
      members: [{ id: 2, email: "s@example.com", name: null }], invites: [],
      audit: [{ at: "2026-12-19T09:00:00Z", who: "s@example.com", action: "changed the cost profile", detail: {} }],
    });
    mount();
    expect(await screen.findByText("You read o@example.com's business.")).toBeInTheDocument();
    expect(screen.getByText("changed the cost profile")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Leave this team" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Remove" })).not.toBeInTheDocument();
  });
});

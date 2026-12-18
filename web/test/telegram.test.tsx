import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { TelegramCard } from "@/components/telegram-card";

/** Telegram: nothing offered without a bot; a code to send when there is one. */

const mocks = vi.hoisted(() => ({ telegram: vi.fn(), connectTelegram: vi.fn(), disconnectTelegram: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return { ...original, api: { ...mocks } };
});

function mount() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <TelegramCard />
    </QueryClientProvider>
  );
}

afterEach(() => vi.clearAllMocks());

describe("telegram", () => {
  it("offers nothing where the installation has no bot", async () => {
    mocks.telegram.mockResolvedValue({ available: false, connected: false, botLink: null, code: null, codeExpiresAt: null });
    mount();
    expect(await screen.findByText("Not available on this installation yet.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Connect Telegram" })).not.toBeInTheDocument();
  });

  it("gives a code to send the bot", async () => {
    mocks.telegram.mockResolvedValue({ available: true, connected: false, botLink: "https://t.me/mg_bot", code: null, codeExpiresAt: null });
    mocks.connectTelegram.mockResolvedValue({
      available: true, connected: false, botLink: "https://t.me/mg_bot", code: "AB12CD34", codeExpiresAt: "2026-12-19T10:00:00Z",
    });
    const user = userEvent.setup();
    mount();
    await user.click(await screen.findByRole("button", { name: "Connect Telegram" }));
    expect(await screen.findByText("/start AB12CD34")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "https://t.me/mg_bot" })).toBeInTheDocument();
  });
});

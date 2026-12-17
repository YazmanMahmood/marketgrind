import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import AppError from "@/app/(app)/error";
import RootError from "@/app/error";
import NotFound from "@/app/not-found";

/**
 * What a reader sees when something is wrong.
 *
 * Three pages for three situations: a URL that is not one, a public page
 * that threw, and a signed-in page that threw. Each must say so in a
 * sentence, offer a way on, and — the one that matters most — never put
 * the error's own message on the page, because an exception's text is
 * written for a developer and sometimes names a table, a path or a host.
 */
describe("the error pages", () => {
  it("offers both doors from a missing page", () => {
    render(<NotFound />);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("There is no page here.");
    expect(screen.getByRole("link", { name: /overview/i })).toHaveAttribute("href", "/overview");
    expect(screen.getByRole("link", { name: /back to the start/i })).toHaveAttribute("href", "/");
  });

  it("lets a signed-in page be retried without naming the fault", async () => {
    const reset = vi.fn();
    vi.spyOn(console, "error").mockImplementation(() => {});
    render(<AppError error={Object.assign(new Error("relation feed_items does not exist"), { digest: "abc123" })} reset={reset} />);

    expect(screen.getByRole("alert")).toHaveTextContent("This page could not be shown.");
    expect(screen.getByRole("alert")).toHaveTextContent("abc123");
    expect(screen.queryByText(/relation feed_items/)).toBeNull();

    await userEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect(reset).toHaveBeenCalledOnce();
  });

  it("does the same for a public page", async () => {
    const reset = vi.fn();
    vi.spyOn(console, "error").mockImplementation(() => {});
    render(<RootError error={new Error("ECONNREFUSED 127.0.0.1:8000")} reset={reset} />);

    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("This page could not be shown.");
    expect(screen.queryByText(/ECONNREFUSED/)).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect(reset).toHaveBeenCalledOnce();
  });
});

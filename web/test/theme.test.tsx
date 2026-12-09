import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ThemeToggle } from "@/components/theme-toggle";
import {
  THEME_BOOT_SCRIPT,
  THEME_KEY,
  getResolvedTheme,
  getThemePreference,
  setThemePreference,
} from "@/lib/theme";

/**
 * Light and dark.
 *
 * The stylesheet keys off one attribute on `<html>`, so what matters is
 * that the attribute is right: before React runs (the boot script), after a
 * click (the store), and when the reader has said nothing (the system).
 * jsdom has no `matchMedia`, which is the "private window" case the store
 * is written to survive — everything here must work with it stubbed and
 * with it absent.
 */

function stubSystem(dark: boolean) {
  vi.stubGlobal(
    "matchMedia",
    vi.fn().mockReturnValue({
      matches: dark,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })
  );
}

beforeEach(() => {
  localStorage.clear();
  document.documentElement.removeAttribute("data-theme");
  document.documentElement.style.colorScheme = "";
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the preference", () => {
  it("follows the system until the reader says otherwise", () => {
    stubSystem(true);
    expect(getThemePreference()).toBe("system");
    expect(getResolvedTheme()).toBe("dark");
  });

  it("ignores a value it did not write", () => {
    localStorage.setItem(THEME_KEY, "sepia");
    expect(getThemePreference()).toBe("system");
  });

  it("is written onto the document, where the stylesheet reads it", () => {
    stubSystem(false);
    setThemePreference("dark");

    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(document.documentElement.style.colorScheme).toBe("dark");
    expect(localStorage.getItem(THEME_KEY)).toBe("dark");
  });

  it("forgets rather than stores 'system'", () => {
    stubSystem(true);
    setThemePreference("dark");
    setThemePreference("system");

    // Nothing stored means the next device, or the next sunset, decides.
    expect(localStorage.getItem(THEME_KEY)).toBeNull();
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
  });

  it("falls back to light where the system cannot be asked", () => {
    // No matchMedia at all. The store must not throw, and must still paint.
    setThemePreference("system");
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
  });
});

describe("the boot script", () => {
  // The script is a string so that it can run before any bundle loads. It
  // repeats the store's resolution logic, so it is held to the same answers.
  it("applies a stored choice before React is up", () => {
    stubSystem(false);
    localStorage.setItem(THEME_KEY, "dark");

    new Function(THEME_BOOT_SCRIPT)();

    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
  });

  it("asks the system when nothing is stored", () => {
    stubSystem(true);

    new Function(THEME_BOOT_SCRIPT)();

    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
  });
});

describe("the toggle", () => {
  it("offers all three choices and marks the current one", () => {
    stubSystem(false);
    render(<ThemeToggle />);

    const radios = screen.getAllByRole("radio");
    expect(radios.map((radio) => radio.getAttribute("aria-label"))).toEqual([
      "Light",
      "Follow system",
      "Dark",
    ]);
    expect(screen.getByRole("radio", { name: "Follow system" })).toHaveAttribute(
      "aria-checked",
      "true"
    );
  });

  it("changes the document on a click", async () => {
    stubSystem(false);
    render(<ThemeToggle />);

    await userEvent.click(screen.getByRole("radio", { name: "Dark" }));

    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(screen.getByRole("radio", { name: "Dark" })).toHaveAttribute(
      "aria-checked",
      "true"
    );
  });
});

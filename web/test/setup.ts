import "@testing-library/jest-dom/vitest";

import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";

/**
 * Between tests, forget everything.
 *
 * `cleanup` unmounts what the last test rendered. Without it a query like
 * "the button labelled Save" starts matching several, and the failure reads
 * as an ambiguous selector rather than as the leak it is.
 */
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

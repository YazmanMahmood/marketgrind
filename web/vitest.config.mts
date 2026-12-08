import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

/**
 * The frontend test suite.
 *
 * It exists because the customer frontend is entirely TypeScript now and
 * nothing tested it. The Jinja pages it replaced had around thirty-five
 * assertions rendered against templates; those went when the templates did,
 * and the rules that were about data moved into the Python API tests. What
 * could not move is everything decided in the browser — what a page shows
 * when a figure is missing, what it does with an error, and whether a form
 * loses work.
 *
 * jsdom rather than a real browser: these are component tests, and the one
 * thing a real browser would add here is minutes per run.
 */
export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./", import.meta.url)),
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./test/setup.ts"],
    include: ["test/**/*.test.ts", "test/**/*.test.tsx"],
  },
});

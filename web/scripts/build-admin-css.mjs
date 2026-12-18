// Compile Tailwind for the admin portal's Jinja templates into one static
// stylesheet, so the portal no longer loads Tailwind's play build from a
// CDN and compiles CSS in the browser (which needed 'unsafe-eval' and a
// third-party host in the content-security policy).
//
//   npm run build:admin-css
//
// Run it after changing a class in app/templates/admin. The output carries
// a fingerprint of every class attribute it was built from, and
// tests/test_admin.py fails when that fingerprint no longer matches the
// templates -- the way a stale stylesheet gets noticed before an admin
// does. Uses the Tailwind already in node_modules; nothing is added.
import { createHash } from "node:crypto";
import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { compile, optimize } from "@tailwindcss/node";
import { Scanner } from "@tailwindcss/oxide";

const here = dirname(fileURLToPath(import.meta.url));
const templates = resolve(here, "../../app/templates/admin");
const output = resolve(here, "../../app/static/css/admin.css");

/** Every class token in the templates, Jinja tags removed, sorted and
 *  unique. tests/test_admin.py computes the same thing the same way. */
export function classFingerprint(dir) {
  const tokens = new Set();
  for (const name of readdirSync(dir).filter((n) => n.endsWith(".html")).sort()) {
    const text = readFileSync(join(dir, name), "utf8");
    for (const match of text.matchAll(/class="([^"]*)"/g)) {
      const bare = match[1].replace(/\{\{.*?\}\}|\{%.*?%\}/gs, " ");
      for (const token of bare.split(/\s+/)) if (token) tokens.add(token);
    }
  }
  return createHash("sha256").update([...tokens].sort().join("\n")).digest("hex");
}

const input = `
@import "tailwindcss";
/* The templates switch dark mode with a class on <html>, set before paint
   by /static/js/admin-theme.js; the default would follow the OS only. */
@custom-variant dark (&:where(.dark, .dark *));
/* The templates were written against Tailwind 3, whose bare \`border\` was
   grey and whose buttons had a pointer. Version 4 changed both defaults;
   these put them back rather than touching every template. */
@layer base {
  *, ::after, ::before, ::backdrop, ::file-selector-button {
    border-color: var(--color-slate-200, currentcolor);
  }
  button:not(:disabled), [role="button"]:not(:disabled) {
    cursor: pointer;
  }
}
`;

const compiler = await compile(input, { base: here, onDependency() {} });
const scanner = new Scanner({ sources: [{ base: templates, pattern: "**/*.html", negated: false }] });
const css = compiler.build(scanner.scan());
const { code } = optimize(css, { minify: true });
const banner = `/* Built by web/scripts/build-admin-css.mjs from app/templates/admin; do not edit.\n   templates:${classFingerprint(templates)} */\n`;
writeFileSync(output, banner + code);
console.log(`${output}: ${(code.length / 1024).toFixed(1)} KB`);

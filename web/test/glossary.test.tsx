import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { GlossaryText } from "@/components/glossary-text";
import { GLOSSARY, annotate } from "@/lib/glossary";

/** Term explainers: definitions only, first mention only, acronyms by exact case. */
describe("glossary", () => {
  it("marks the first mention of each term, longest form first", () => {
    const pieces = annotate("The OGRA review followed the MPC. The MPC met again; policy rate held.");
    const marked = pieces.filter((piece) => typeof piece !== "string").map((piece) => (piece as { text: string }).text);
    expect(marked).toEqual(["OGRA review", "MPC", "policy rate"]);
  });

  it("matches acronyms only in their own case and as whole words", () => {
    const marked = (text: string) =>
      annotate(text).filter((piece) => typeof piece !== "string").map((piece) => (piece as { text: string }).text);
    expect(marked("an sro and a mpc")).toEqual([]);
    expect(marked("PSXL and SPIDER")).toEqual([]);
    expect(marked("FBR issued S.R.O. 2388(I)/2026")).toEqual(["FBR", "S.R.O."]);
  });

  it("keeps the text intact", () => {
    const text = "NEPRA approved an FCA for withholding tax filers.";
    expect(annotate(text).map((piece) => (typeof piece === "string" ? piece : piece.text)).join("")).toBe(text);
  });

  it("holds no figures, which would go stale", () => {
    for (const entry of GLOSSARY) expect(entry.meaning, entry.term).not.toMatch(/\d/);
  });

  it("explains a term on focus", () => {
    render(<p><GlossaryText text="Rates follow the policy rate." /></p>);
    const term = screen.getByRole("button", { name: "policy rate" });
    expect(term).toHaveAccessibleDescription(expect.stringContaining("central bank"));
  });
});

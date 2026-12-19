import { describe, expect, it } from "vitest";

import { REGISTRIES, registriesFor } from "@/lib/registries";

/** Registry links: official registers only, one per market, the name encoded. */
describe("registries", () => {
  it("lists the registers for the markets followed, in order", () => {
    expect(registriesFor(["gb", "PK", "AU"]).map((row) => row.country)).toEqual(["GB", "AU"]);
  });

  it("puts the company name into the search safely", () => {
    const uk = REGISTRIES.find((row) => row.country === "GB")!;
    expect(uk.url("Marks & Spencer")).toBe(
      "https://find-and-update.company-information.service.gov.uk/search/companies?q=Marks%20%26%20Spencer"
    );
  });

  it("links only to official government addresses over https", () => {
    for (const row of REGISTRIES) expect(row.url("x")).toMatch(/^https:\/\/[a-z.-]*(gov\.uk|gov\.au|cro\.ie|sec\.gov|go\.ke|gov\.bd)\//);
  });

  it("says why when a register could not be confirmed", () => {
    for (const row of REGISTRIES) if (!row.checked) expect(row.note).toBeTruthy();
  });
});

import { describe, expect, it } from "vitest";

import { identitySchema, modelSchema } from "@/lib/onboarding-schema";

/**
 * The onboarding schemas.
 *
 * Step two says the industry is the one answer we need. A blank <select>
 * submits "" rather than undefined, and "" fails an enum, so until this
 * was caught Continue silently refused until business type, country and
 * size were all chosen as well. The page test chose them to get past it;
 * this is the rule itself.
 */
describe("optional choices", () => {
  it("treats a blank select as not answered", () => {
    const result = identitySchema.safeParse({
      companyName: "Chenab Weaving Mills",
      industry: "textile",
      country: "",
      businessType: "",
      size: "",
    });
    expect(result.success).toBe(true);
    if (result.success) {
      expect(result.data.businessType).toBeUndefined();
      expect(result.data.size).toBeUndefined();
      expect(result.data.country).toBeUndefined();
    }
  });

  it("still refuses a value that is not one of the choices", () => {
    const result = identitySchema.safeParse({
      companyName: "Chenab Weaving Mills",
      industry: "textile",
      businessType: "conglomerate",
    });
    expect(result.success).toBe(false);
  });

  it("keeps a real choice", () => {
    const result = identitySchema.safeParse({
      companyName: "Chenab Weaving Mills",
      industry: "textile",
      size: "medium",
      country: "PK",
    });
    expect(result.success).toBe(true);
    if (result.success) expect(result.data.size).toBe("medium");
  });

  it("applies the same rule to the sales model on step three", () => {
    expect(modelSchema.safeParse({ salesModel: "" }).success).toBe(true);
    expect(modelSchema.safeParse({ salesModel: "b2b" }).success).toBe(true);
  });
});

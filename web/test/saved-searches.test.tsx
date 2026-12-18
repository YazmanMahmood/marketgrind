import { describe, expect, it } from "vitest";

import { nameFor, searchHref } from "@/components/saved-searches";

/** Saved searches reopen exactly the feed they were saved from. */
describe("saved searches", () => {
  it("reopens the same feed URL", () => {
    expect(searchHref({ id: 1, name: "x", query: "cement", filters: { topic: "fuel", unread: "1" } })).toBe(
      "/feed?q=cement&topic=fuel&unread=1"
    );
    expect(searchHref({ id: 2, name: "all", query: null, filters: {} })).toBe("/feed");
  });

  it("names a search by what it filters on", () => {
    expect(nameFor("cement", { topic: "fuel" })).toBe("“cement”, Fuel");
    expect(nameFor(undefined, {})).toBe("All items");
  });
});

import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { DigestSchedule } from "@/components/settings-forms";
import type { Settings } from "@/lib/types";

/** Daily or weekly, sections, quiet hours. */

const START = {
  digestEnabled: true,
  immediateAlertsEnabled: true,
  digestHour: 8,
  timezone: "Asia/Karachi",
  timezoneLabel: "Pakistan time",
  timezoneChoices: ["Asia/Karachi"],
  suppressedReason: null,
  digestFrequency: "daily",
  digestWeekday: 0,
  digestSections: null,
  sectionChoices: [
    { key: "companies", label: "Companies you watch" },
    { key: "local", label: "Where you operate" },
  ],
  quietStart: null,
  quietEnd: null,
} as unknown as Settings["email"];

const changes: Settings["email"][] = [];
function Harness() {
  const [draft, setDraft] = useState(START);
  return (
    <DigestSchedule
      draft={draft}
      setDraft={(next) => {
        changes.push(next);
        setDraft(next);
      }}
    />
  );
}
const latest = () => changes[changes.length - 1];

describe("digest schedule", () => {
  it("asks for a weekday only for a weekly digest, keeps one section, and sets quiet hours", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    expect(screen.queryByText("On")).not.toBeInTheDocument();
    expect(screen.getByText("Urgent items are always included.")).toBeInTheDocument();

    await user.click(screen.getByRole("checkbox", { name: "Where you operate" }));
    expect(latest().digestSections).toEqual(["companies"]);
    expect(screen.getByRole("checkbox", { name: "Companies you watch" })).toBeDisabled();

    await user.click(screen.getByRole("checkbox", { name: /Quiet hours/ }));
    expect([latest().quietStart, latest().quietEnd]).toEqual([22, 7]);
  });
});

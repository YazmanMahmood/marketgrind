import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { NewslettersPage } from "@/components/sections/newsletters";
import type { Newsletters, RebuiltIssue } from "@/lib/types";

/**
 * The Newsletters page.
 *
 * What it must get right: the schedule sentence tells the truth about
 * whether anything will go; an empty next issue names the hour it would
 * have gone; the email is shown as the inbox gets it; and reading an old
 * issue says it is a rebuild rather than the message as sent.
 */

const mocks = vi.hoisted(() => ({
  newsletters: vi.fn(),
  newsletterIssue: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  api: {
    newsletters: mocks.newsletters,
    newsletterIssue: mocks.newsletterIssue,
  },
}));

const BASE: Newsletters = {
  schedule: {
    enabled: true,
    hour: 8,
    nextAt: "2026-12-10T08:00:00+05:00",
    suppressed: false,
    suppressedReason: null,
    timezone: "Asia/Karachi",
    timezoneLabel: "Asia/Karachi (PKT)",
  },
  next: null,
  issues: [],
  total: 0,
};

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <NewslettersPage />
    </QueryClientProvider>
  );
}

afterEach(() => {
  vi.clearAllMocks();
});

describe("the schedule", () => {
  it("says when the next issue goes, on the reader's clock and not the browser's", async () => {
    mocks.newsletters.mockResolvedValue(BASE);
    mount();
    expect(
      await screen.findByText("The next issue goes 10 Dec at 08:00, Asia/Karachi (PKT).")
    ).toBeInTheDocument();
  });

  it("tells a bounced address apart from a reader who opted out", async () => {
    mocks.newsletters.mockResolvedValue({
      ...BASE,
      schedule: { ...BASE.schedule, nextAt: null, suppressed: true, suppressedReason: "bounced" },
    });
    mount();
    expect(await screen.findByText(/Your address bounced/)).toBeInTheDocument();
    expect(screen.queryByText(/next issue goes/)).not.toBeInTheDocument();
  });
});

describe("the next issue", () => {
  it("names the hour nothing would go at when there is nothing to send", async () => {
    mocks.newsletters.mockResolvedValue(BASE);
    mount();
    expect(await screen.findByText("The next issue is empty so far.")).toBeInTheDocument();
    expect(screen.getByText(/no email would go at 08:00/)).toBeInTheDocument();
  });

  it("shows the email as it would be sent, counts and all", async () => {
    mocks.newsletters.mockResolvedValue({
      ...BASE,
      next: {
        subject: "Govt raises petrol price (+2 more)",
        itemCount: 3,
        urgentCount: 1,
        findingCount: 2,
        html: "<!doctype html><html><body><p>Good morning, Imran.</p></body></html>",
        windowDays: 3,
      },
    });
    mount();

    const frame = (await screen.findByTitle(
      "The next issue, as it would be sent"
    )) as HTMLIFrameElement;
    expect(frame.getAttribute("srcdoc")).toContain("Good morning, Imran.");
    expect(frame.getAttribute("sandbox")).not.toContain("allow-scripts");
    expect(screen.getByText(/3 items · 1 urgent · 2 competitor findings/)).toBeInTheDocument();
    expect(screen.getByText("Govt raises petrol price (+2 more)")).toBeInTheDocument();
  });
});

describe("a past issue", () => {
  it("is fetched only when asked for, and says it is a rebuild", async () => {
    const issue = {
      id: 5,
      subject: "Story 1 (+1 more)",
      status: "sent",
      sentAt: "2026-11-03T03:00:00Z",
      itemCount: 2,
    };
    mocks.newsletters.mockResolvedValue({ ...BASE, issues: [issue], total: 1 });
    const rebuilt: RebuiltIssue = {
      issue,
      html: "<!doctype html><html><body><p>Story 1</p></body></html>",
      note: "Rebuilt from the record of what this issue carried, as those articles read today. The 'what your competitors said' section is not kept.",
      missing: 1,
    };
    mocks.newsletterIssue.mockResolvedValue(rebuilt);
    mount();

    expect(await screen.findByText("1 issue sent")).toBeInTheDocument();
    expect(mocks.newsletterIssue).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole("button", { name: "Read again" }));

    await waitFor(() => expect(mocks.newsletterIssue).toHaveBeenCalledWith(5));
    expect(await screen.findByText(/Rebuilt from the record/)).toBeInTheDocument();
    expect(screen.getByText(/1 of its articles no longer exist/)).toBeInTheDocument();
    const frame = screen.getByTitle(/rebuilt$/) as HTMLIFrameElement;
    expect(frame.getAttribute("srcdoc")).toContain("Story 1");
  });
});

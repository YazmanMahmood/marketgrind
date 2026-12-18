import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import RegulationsPage from "@/app/(app)/market/regulations/page";
import { daysUntil } from "@/lib/regulations";

/** Regulations: the publisher's dates, and a reason where a market has no source. */

const mocks = vi.hoisted(() => ({ regulations: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/lib/api")>();
  return { ...original, api: { ...mocks } };
});

afterEach(() => vi.clearAllMocks());

describe("regulations", () => {
  it("counts whole days to a date", () => {
    expect(daysUntil("2026-12-24", new Date(2026, 11, 19, 23, 30))).toBe(5);
  });

  it("shows the number, the dates, the source, and why a market has none", async () => {
    mocks.regulations.mockResolvedValue({
      items: [
        {
          id: 1, country: "GB", source: "legislation.gov.uk", number: "S.I. 2026/1367",
          title: "The Housing (Tenancy Deposit Schemes) Order 2026", summary: null,
          url: "https://www.legislation.gov.uk/uksi/2026/1367/made",
          issuedOn: "2026-12-16", effectiveOn: "2099-03-01", sectors: ["Housing, England"],
        },
      ],
      coverage: [
        { country: "GB", source: "legislation.gov.uk", licence: "Open Government Licence v3.0", note: null },
        { country: "PK", source: null, licence: null, note: "Needs permission first." },
      ],
    });
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <RegulationsPage />
      </QueryClientProvider>
    );
    expect(await screen.findByRole("link", { name: "The Housing (Tenancy Deposit Schemes) Order 2026" })).toHaveAttribute(
      "href",
      "https://www.legislation.gov.uk/uksi/2026/1367/made"
    );
    expect(screen.getByText(/S\.I\. 2026\/1367/)).toBeInTheDocument();
    expect(screen.getByText(/Takes effect .* in \d+ days/)).toBeInTheDocument();
    expect(screen.getByText("Needs permission first.")).toBeInTheDocument();
  });
});

import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { Badge, sentenceCase } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { EvidenceQuote } from "@/components/ui/evidence-quote";
import { Checkbox, Field, Input } from "@/components/ui/field";
import { Kpi, isMissing } from "@/components/ui/kpi";
import { ListRow } from "@/components/ui/list-row";
import { MoneyRange } from "@/components/ui/money-range";
import { SkeletonRows } from "@/components/ui/skeleton";
import { TOAST_MS, ToastProvider, useToast } from "@/components/ui/toast";
import { Tooltip, TooltipProvider } from "@/components/ui/tooltip";

/**
 * The component set. Each test is a rule the brief wrote down: a loading
 * button cannot be pressed twice, a field tells a screen reader about its
 * error, a badge is sentence case, a tile never shows a dash, a range
 * never collapses, a row is one link, a toast leaves on its own.
 */

describe("Button", () => {
  it("cannot be pressed while loading, and says so", () => {
    const onClick = vi.fn();
    render(
      <Button loading onClick={onClick}>
        Save
      </Button>
    );
    const button = screen.getByRole("button");
    // Not disabled: a disabled button drops focus to the page. It refuses
    // the press instead, and says it is busy.
    expect(button).not.toBeDisabled();
    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(button).toHaveAttribute("aria-busy", "true");
    button.click();
    expect(onClick).not.toHaveBeenCalled();
    expect(screen.getByText("Working")).toBeInTheDocument();
  });

  it("keeps the label in the document while loading, so the width holds", () => {
    render(<Button loading>Save</Button>);
    expect(screen.getByText("Save")).toHaveClass("invisible");
  });
});

describe("Field", () => {
  it("wires the label, the help and the error to the control", () => {
    const { rerender } = render(
      <Field label="Email" help="Where we write to you.">
        <Input />
      </Field>
    );
    const input = screen.getByLabelText("Email");
    expect(input).toHaveAccessibleDescription("Where we write to you.");
    expect(input).not.toHaveAttribute("aria-invalid");

    rerender(
      <Field label="Email" help="Where we write to you." error="That is not an address.">
        <Input />
      </Field>
    );
    expect(screen.getByLabelText("Email")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText("Email")).toHaveAccessibleDescription("That is not an address.");
    expect(screen.getByRole("alert")).toHaveTextContent("That is not an address.");
    expect(screen.queryByText("Where we write to you.")).toBeNull();
  });

  it("gives a checkbox its label and its help", async () => {
    const onChange = vi.fn();
    render(<Checkbox label="Urgent alerts" help="Sent as they happen." checked={false} onCheckedChange={onChange} />);
    const box = screen.getByRole("checkbox", { name: "Urgent alerts" });
    expect(box).toHaveAccessibleDescription("Sent as they happen.");
    await userEvent.click(box);
    expect(onChange).toHaveBeenCalledWith(true);
  });
});

describe("Badge", () => {
  it("is sentence case: a shout comes down, an abbreviation stays", () => {
    expect(sentenceCase("URGENT")).toBe("Urgent");
    expect(sentenceCase("urgent")).toBe("Urgent");
    expect(sentenceCase("in your favour")).toBe("In your favour");
    expect(sentenceCase("USD/PKR")).toBe("USD/PKR");
    expect(sentenceCase("KSE-100")).toBe("KSE-100");
    render(<Badge tone="negative">URGENT</Badge>);
    expect(screen.getByText("Urgent")).toBeInTheDocument();
  });
});

describe("Kpi", () => {
  it("shows the caption alone, in attention, when there is no value", () => {
    render(<Kpi label="Cost exposure" caption="Add your costs to see this" />);
    expect(screen.getByText("Add your costs to see this")).toHaveClass("text-attention-text");
    expect(screen.queryByText(/[—–-]/)).toBeNull();
  });

  it("treats a dash of any kind as no value", () => {
    expect(isMissing("—")).toBe(true);
    expect(isMissing("–")).toBe(true);
    expect(isMissing("--")).toBe(true);
    expect(isMissing("")).toBe(true);
    expect(isMissing("0")).toBe(false);
    render(<Kpi label="Cost exposure" value="—" caption="add your cost split to price this" />);
    expect(screen.queryByText("—")).toBeNull();
    expect(screen.getByText("add your cost split to price this")).toHaveClass("text-attention-text");
  });

  it("is a link when it has somewhere to go", () => {
    render(<Kpi label="Needs attention" value="31" caption="within days" href="/feed?urgency=high" />);
    expect(screen.getByRole("link")).toHaveAttribute("href", "/feed?urgency=high");
  });
});

describe("MoneyRange", () => {
  it("always shows both ends", () => {
    render(<MoneyRange low={6200} high={9600} currency="PKR" per="month" />);
    expect(screen.getByText(/6,200/)).toHaveTextContent("Rs 6,200 – Rs 9,600 / month");
  });

  it("writes an exact figure once, and nothing for a missing one", () => {
    const { container, rerender } = render(<MoneyRange low={4000} high={4000} currency="PKR" />);
    expect(container.textContent).toBe("Rs 4,000");
    rerender(<MoneyRange low={null} high={9600} currency="PKR" />);
    expect(container.textContent).toBe("");
  });
});

describe("ListRow", () => {
  it("is one link carrying the headline, the why and the metadata", () => {
    render(
      <ListRow
        href="/feed/7"
        tone="urgent"
        title="SBP holds policy rate at 12%"
        why="Your loan reprices in March."
        meta={["Interest rate", null, "Dawn", "2d ago"]}
      />
    );
    const links = screen.getAllByRole("link");
    expect(links).toHaveLength(1);
    expect(links[0]).toHaveAttribute("href", "/feed/7");
    expect(links[0]).toHaveTextContent("SBP holds policy rate at 12%");
    expect(links[0]).toHaveTextContent("Your loan reprices in March.");
    expect(links[0]).toHaveTextContent("Interest rate · Dawn · 2d ago");
    expect(links[0].querySelector(".bg-negative")).not.toBeNull();
  });
});

describe("EmptyState and skeletons", () => {
  it("has one sentence and one action", () => {
    render(<EmptyState title="Nothing matched." action={<Button>Clear</Button>} />);
    expect(screen.getByText("Nothing matched.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Clear" })).toBeInTheDocument();
    render(<EmptyState title="Could not load." description="Try again in a moment." />);
    expect(screen.getByText("Could not load.")).toBeInTheDocument();
    expect(screen.getByText("Try again in a moment.")).toBeInTheDocument();
  });

  it("tells a screen reader the page is loading, once", () => {
    render(<SkeletonRows rows={4} />);
    const status = screen.getByRole("status", { name: "Loading" });
    expect(status).toHaveAttribute("aria-busy", "true");
  });
});

describe("EvidenceQuote", () => {
  it("quotes the publisher and links the article", () => {
    render(<EvidenceQuote quote="Petrol will cost Rs311." sourceName="Dawn" sourceUrl="https://www.dawn.com/x" when="15 Dec" />);
    expect(screen.getByText(/Petrol will cost Rs311\./)).toBeInTheDocument();
    const link = screen.getByRole("link", { name: "Dawn" });
    expect(link).toHaveAttribute("href", "https://www.dawn.com/x");
    expect(link).toHaveAttribute("rel", expect.stringContaining("noopener"));
  });

  it("does not link a source that is not http", () => {
    render(<EvidenceQuote quote="x" sourceName="Dawn" sourceUrl="javascript:alert(1)" />);
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByText("Dawn")).toBeInTheDocument();
  });
});

describe("Tooltip", () => {
  it("carries its text for a screen reader without being opened", () => {
    render(
      <TooltipProvider>
        <Tooltip content="Read out of the article." />
      </TooltipProvider>
    );
    expect(screen.getByRole("button", { name: /How we know this\. Read out of the article\./ })).toBeInTheDocument();
  });
});

function Confirmer() {
  const toast = useToast();
  return (
    <button type="button" onClick={() => toast({ title: "Saved", tone: "positive" })}>
      save
    </button>
  );
}

describe("Toast", () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));
  afterEach(() => vi.useRealTimers());

  it("appears in a polite region, can be dismissed, and leaves on its own", async () => {
    render(
      <ToastProvider>
        <Confirmer />
      </ToastProvider>
    );
    const region = screen.getByRole("status");
    expect(region).toHaveAttribute("aria-live", "polite");

    await userEvent.click(screen.getByRole("button", { name: "save" }));
    expect(region).toHaveTextContent("Saved");

    await act(async () => {
      vi.advanceTimersByTime(TOAST_MS + 50);
    });
    expect(region).not.toHaveTextContent("Saved");

    await userEvent.click(screen.getByRole("button", { name: "save" }));
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(region).not.toHaveTextContent("Saved");
  });
});

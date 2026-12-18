"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import {
  Button,
  Card,
  CardBody,
  CardHeader,
  EstimateFootnote,
  Field,
  Input,
  MoneyRange,
  Select,
} from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { label, percent } from "@/lib/format";

/**
 * What if: "if diesel rises 10%, what does it cost me?"
 *
 * Worked out on the server by the same formula that prices real articles,
 * against the reader's own profile, and shown as a range with its
 * assumptions. The reader chose the change, so the answer is an estimate of
 * a hypothetical and says so; nothing here is a forecast.
 */
export function WhatIfCard() {
  const choices = useQuery({ queryKey: ["what-if"], queryFn: () => api.whatIf() });
  const [scenario, setScenario] = useState("diesel");
  const [commodity, setCommodity] = useState("");
  const [change, setChange] = useState("10");
  const [asked, setAsked] = useState<{ scenario: string; change: number; commodity?: string } | null>(null);

  const answer = useQuery({
    queryKey: ["what-if", asked],
    queryFn: () => api.whatIf(asked!),
    enabled: asked !== null,
  });

  const scenarios = choices.data?.scenarios ?? [];
  const unit = scenario === "commodity" ? "percent" : scenarios.find((item) => item.key === scenario)?.unit ?? "percent";
  const value = Number(change);
  const valid = change.trim() !== "" && Number.isFinite(value);
  const impact = answer.data?.impact;

  return (
    <Card>
      <CardHeader
        title="What if"
        help="The same arithmetic as a real estimate, on a change you choose. A range, with its assumptions; not a forecast."
      />
      <CardBody>
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (valid) {
              setAsked({ scenario, change: value, commodity: scenario === "commodity" ? commodity : undefined });
            }
          }}
        >
          <Field label="If" className="w-56">
            <Select value={scenario} onChange={(event) => setScenario(event.target.value)}>
              {scenarios.map((item) => (
                <option key={item.key} value={item.key}>
                  {item.label}
                </option>
              ))}
              {(choices.data?.commodities.length ?? 0) > 0 && <option value="commodity">Something you buy</option>}
            </Select>
          </Field>
          {scenario === "commodity" && (
            <Field label="Which" className="w-44">
              <Select value={commodity} onChange={(event) => setCommodity(event.target.value)}>
                <option value="">Choose…</option>
                {(choices.data?.commodities ?? []).map((name) => (
                  <option key={name} value={name}>
                    {label(name)}
                  </option>
                ))}
              </Select>
            </Field>
          )}
          <Field label={unit === "percentage_points" ? "Changes by (points)" : "Changes by (%)"} className="w-36">
            <Input inputMode="decimal" value={change} onChange={(event) => setChange(event.target.value)} />
          </Field>
          <Button type="submit" variant="primary" disabled={!valid} loading={answer.isFetching}>
            Work it out
          </Button>
        </form>

        {impact && (
          <div className="mt-4 space-y-2" aria-live="polite">
            {impact.estimated && impact.amountLow !== null ? (
              <>
                <p className="text-small text-text-subtle">Estimate of a change you chose</p>
                <p className="text-h3 font-semibold">
                  <MoneyRange
                    low={impact.amountLow}
                    high={impact.amountHigh}
                    currency={impact.currency}
                    tone={(impact.amountHigh ?? 0) < 0 ? "positive" : "negative"}
                  />{" "}
                  <span className="text-small font-normal text-text-subtle">a month</span>
                </p>
                {impact.pctLow !== null && impact.pctHigh !== null && (
                  <p className="text-small text-text-muted">
                    {percent(Math.abs(impact.pctLow))} to {percent(Math.abs(impact.pctHigh))} of your monthly costs.
                  </p>
                )}
                {impact.explanation && <p className="text-body text-text-muted">{impact.explanation}</p>}
                {impact.assumptions.length > 0 && (
                  <ul className="list-disc space-y-0.5 ps-4 text-small text-text-subtle">
                    {impact.assumptions.map((line, index) => (
                      <li key={index}>{line}</li>
                    ))}
                  </ul>
                )}
              </>
            ) : (
              <p className="text-body text-attention-text">{impact.unestimableReason}</p>
            )}
            <EstimateFootnote />
          </div>
        )}
      </CardBody>
    </Card>
  );
}

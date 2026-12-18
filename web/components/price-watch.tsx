"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { Button, Field, Input, Select, useToast } from "@/components/ui/primitives";
import { ApiError, api } from "@/lib/api";
import { figure, fullDate, label } from "@/lib/format";
import type { PriceWatch } from "@/lib/types";

/**
 * Price watch, on the price the reader is looking at: "tell me when it goes
 * above or below this". It fires on the first verified figure printed from
 * now on, in the same unit, and then waits to be set again. Every figure
 * it reports is one an article printed; nothing is interpolated.
 */
export function PriceWatchPanel({
  commodity,
  unit,
  latest,
}: {
  commodity: string;
  unit: string | null;
  latest: number | null;
}) {
  const client = useQueryClient();
  const toast = useToast();
  const [direction, setDirection] = useState<"above" | "below">("above");
  const [threshold, setThreshold] = useState(latest !== null ? String(latest) : "");
  const watches = useQuery({ queryKey: ["price-watches"], queryFn: api.priceWatches });
  const mine = (watches.data ?? []).filter((watch) => watch.commodity === commodity);

  const refresh = () => client.invalidateQueries({ queryKey: ["price-watches"] });
  const add = useMutation({
    mutationFn: () =>
      api.addPriceWatch({ commodity, direction, threshold: Number(threshold), unit }),
    onSuccess: () => {
      toast({ title: "Watching", description: `${label(commodity)} ${direction} ${threshold}.`, tone: "positive" });
      return refresh();
    },
  });
  const remove = useMutation({ mutationFn: api.deletePriceWatch, onSuccess: refresh });
  const rearm = useMutation({ mutationFn: api.rearmPriceWatch, onSuccess: refresh });
  const value = Number(threshold);
  const valid = threshold.trim() !== "" && Number.isFinite(value) && value > 0;

  return (
    <div className="border-t border-border pt-3">
      <p className="text-overline uppercase text-text-subtle">Price watch</p>
      <form
        className="mt-2 flex flex-wrap items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          if (valid) add.mutate();
        }}
      >
        <Field label="Tell me when it goes" className="w-36">
          <Select
            value={direction}
            onChange={(event) => setDirection(event.target.value as "above" | "below")}
          >
            <option value="above">above</option>
            <option value="below">below</option>
          </Select>
        </Field>
        <Field label={unit ? `Price (${unit.replace(/_/g, " ")})` : "Price"} className="w-44">
          <Input
            inputMode="decimal"
            value={threshold}
            onChange={(event) => setThreshold(event.target.value)}
          />
        </Field>
        <Button type="submit" variant="primary" loading={add.isPending} disabled={!valid}>
          Watch
        </Button>
      </form>
      {add.error && (
        <p role="alert" className="mt-1 text-small text-negative-text">
          {add.error instanceof ApiError ? add.error.message : "That did not save."}
        </p>
      )}
      {mine.length > 0 && (
        <ul className="mt-3 divide-y divide-border">
          {mine.map((watch: PriceWatch) => (
            <li key={watch.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-small">
              <span>
                {watch.active ? "Watching" : "Fired"}: {watch.direction} {figure(watch.threshold)}
                {watch.triggeredAt && watch.triggeredValue !== null && (
                  <span className="text-text-muted">
                    {" "}· printed at {figure(watch.triggeredValue)} on {fullDate(watch.triggeredAt)}
                    {watch.triggeredArticleId && (
                      <>
                        {" "}
                        <Link href={`/feed/${watch.triggeredArticleId}`} className="underline underline-offset-2">
                          the article
                        </Link>
                      </>
                    )}
                  </span>
                )}
              </span>
              <span className="flex gap-1">
                {!watch.active && (
                  <Button size="sm" variant="ghost" onClick={() => rearm.mutate(watch.id)}>
                    Watch again
                  </Button>
                )}
                <Button size="sm" variant="ghost" onClick={() => remove.mutate(watch.id)}>
                  Remove
                </Button>
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { WatchNextList } from "@/components/watch-next";
import { Card, CardBody, PageHeader, Segmented, SkeletonRows } from "@/components/ui/primitives";
import { api } from "@/lib/api";

const WINDOWS = [
  { value: "14", label: "14 days" },
  { value: "30", label: "30 days" },
  { value: "90", label: "90 days" },
];

/**
 * What to watch next, in full: every dated event in the reader's markets
 * from official calendars, with the page each was read from. Nothing is
 * predicted; a market without a calendar is named as such.
 */
export default function CalendarPage() {
  const [days, setDays] = useState("30");
  const calendar = useQuery({
    queryKey: ["calendar", days],
    queryFn: () => api.calendar(Number(days)),
  });

  return (
    <div className="space-y-5">
      <PageHeader
        title="What to watch next"
        lede="Dates from official calendars that move costs: rate decisions, inflation releases, fuel reviews, tax deadlines and regulations taking effect."
        action={<Segmented label="Window" options={WINDOWS} value={days} onChange={setDays} />}
      />
      <Card>
        <CardBody>
          {calendar.isLoading || !calendar.data ? (
            <SkeletonRows rows={6} />
          ) : (
            <WatchNextList data={calendar.data} />
          )}
        </CardBody>
      </Card>
    </div>
  );
}

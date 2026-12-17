"use client";

import { AlertsPage } from "@/components/sections/alerts";
import { MonitoringSection } from "@/components/sections/monitoring";
import { NewslettersPage } from "@/components/sections/newsletters";
import { SettingsForms } from "@/components/settings-forms";
import { PageHeader } from "@/components/ui/primitives";

/**
 * Alerts & email: everything about what we send and why, on one page.
 *
 * Three pages used to answer this -- the alert record, the newsletters,
 * the monitoring rules -- and the email settings sat on a fourth. A
 * reader who got too many emails had to visit all of them to find the
 * setting making the noise. Now the setting is at the top and the record
 * of what it produced follows, in sections a link can reach by anchor.
 */
export default function AlertsAndEmailPage() {
  return (
    <div className="space-y-10">
      <PageHeader title="Alerts & email" lede="What we send you, when, and the rules that decide it." />
      {/* The card carries its own "Email" heading; a second one above it
          would read twice. The anchor sits on the section instead. */}
      <section id="email" aria-label="Email" className="scroll-mt-20">
        <SettingsForms section="email" />
      </section>
      <section aria-labelledby="alerts">
        <AlertsPage embedded />
      </section>
      <section aria-labelledby="newsletters">
        <NewslettersPage embedded />
      </section>
      <section aria-labelledby="monitoring">
        <MonitoringSection embedded />
      </section>
    </div>
  );
}

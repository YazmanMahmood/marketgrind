import type { Metadata } from "next";
import Link from "next/link";

import { Prose, PublicShell, Section } from "@/components/public-shell";
import { CONTACT_EMAIL, SITE_NAME } from "@/lib/site";

export const metadata: Metadata = {
  title: "Terms of service",
  description: `The terms on which ${SITE_NAME} is offered: what it is, what it is not, what is asked of you, and what you can expect.`,
  alternates: { canonical: "/terms" },
};

/**
 * The terms of service. Plain sentences, in the order a reader would ask
 * the questions. Like the privacy page, written from what the product
 * actually does and not reviewed by a lawyer.
 */
export default function TermsPage() {
  return (
    <PublicShell>
      <Prose title="Terms of service" updated="2026-12-18">
        <p>
          These are the terms on which {SITE_NAME} is offered. By creating an account you accept
          them. They are short because the product is simple; where they are silent, the{" "}
          <Link href="/privacy" className="underline underline-offset-2">
            privacy policy
          </Link>{" "}
          and ordinary good faith apply.
        </p>

        <Section title="What the service is">
          <p>
            {SITE_NAME} reads publicly available business news and public company information,
            selects what appears to concern your business, estimates what it may cost you, and
            presents it on a set of pages and, if you choose, in email. It is a reading and
            estimating tool. It does not trade, advise, broker or act for you.
          </p>
        </Section>

        <Section title="What it is not">
          <ul className="list-disc space-y-1 ps-5">
            <li>
              <strong>Not financial, legal or professional advice.</strong> Every estimate is
              based on your profile and public figures, is shown as a range with its assumptions,
              and may be wrong. Decisions you take on the strength of it are yours.
            </li>
            <li>
              <strong>Not a guarantee of completeness.</strong> The product reads the sources it
              has been given, when they are reachable and when they publish. Something that
              matters to you may not have been published, may have been published somewhere it
              does not read, or may have been read and judged not to concern you.
            </li>
            <li>
              <strong>Not the publishers&apos; work.</strong> Headlines, sources, dates and links
              belong to the publications they point to; the summaries and estimates are ours.
              Follow the link to read the original.
            </li>
          </ul>
        </Section>

        <Section title="Your account">
          <p>
            You need to be at least eighteen and acting for a business. Keep your password to
            yourself; what is done with your account is treated as done by you until you tell
            us otherwise. One account is for one person — colleagues should have their own. Give
            a profile that is true in substance: the product is only as good as what it knows
            about you.
          </p>
        </Section>

        <Section title="What you may not do">
          <ul className="list-disc space-y-1 ps-5">
            <li>
              Copy the product&apos;s pages, data or email at scale, by hand or by script, to
              build something that competes with it or to republish its content.
            </li>
            <li>
              Try to reach another account&apos;s data, defeat the rate limits, or probe the
              service for weaknesses without written permission. If you find one by accident,
              tell us at the address below and we will be grateful.
            </li>
            <li>Use the service to break the law or a publisher&apos;s rights.</li>
          </ul>
        </Section>

        <Section title="Availability and changes">
          <p>
            The service is offered as it is. It will sometimes be down, sometimes slow, and its
            sources will sometimes be unreachable; no particular level of uptime is promised.
            Features change as the product improves, and a feature can be withdrawn. Material
            changes to these terms will be announced in the product and dated at the top of this
            page; continuing to use the service after that is acceptance of them.
          </p>
        </Section>

        <Section title="Ending the agreement">
          <p>
            You can stop at any time by writing to the address below and asking for the account
            to be removed. We can suspend or close an account that breaks these terms, or if the
            service is discontinued, with as much notice as the circumstances allow.
          </p>
        </Section>

        <Section title="Liability">
          <p>
            To the extent the law allows, {SITE_NAME} is not liable for loss arising from reliance
            on its summaries or estimates, from a development it did not surface, from the
            service being unavailable, or from anything a third-party publisher or provider did.
            Nothing here limits liability that the law does not allow to be limited.
          </p>
        </Section>

        <Section title="Law and contact">
          <p>
            These terms are governed by the law of Pakistan, where {SITE_NAME} is operated. If you
            use the service from the United Kingdom, the European Union, Australia or the United
            States, nothing here takes away a protection that the law of your country gives you
            and does not let you give up, and any such law applies to you alongside these terms.
            This paragraph was drafted from the product, not by a lawyer, and is awaiting legal
            review. Questions, complaints and requests go to{" "}
            <a href={`mailto:${CONTACT_EMAIL}`} className="underline underline-offset-2">
              {CONTACT_EMAIL}
            </a>
            .
          </p>
        </Section>
      </Prose>
    </PublicShell>
  );
}

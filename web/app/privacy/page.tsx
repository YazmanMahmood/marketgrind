import type { Metadata } from "next";
import Link from "next/link";

import { Prose, PublicShell, Section } from "@/components/public-shell";
import { CONTACT_EMAIL, EMAIL_PROVIDER_REGION, HOST_REGION, SITE_NAME } from "@/lib/site";

export const metadata: Metadata = {
  title: "Privacy",
  description: `What ${SITE_NAME} collects about you and your business, what it does with it, who else sees it, and how to have it changed or removed.`,
  alternates: { canonical: "/privacy" },
};

/**
 * The privacy policy.
 *
 * Written from the code rather than from a template: every claim below
 * corresponds to something the application does or deliberately does not
 * do. If the application changes — a new processor, a new cookie, a new
 * field in the profile — this page changes with it, and the date at the
 * top moves. It has not been reviewed by a lawyer, and the README says so.
 */
export default function PrivacyPage() {
  return (
    <PublicShell>
      <Prose title="Privacy" updated="2026-12-18">
        <p className="rounded-control border border-attention/25 bg-attention-soft px-3 py-2 text-small text-attention-text">
          Drafted from what the code does, for legal review. It is not legal advice, and the
          region sections below are a statement of intent until a lawyer has checked them.
        </p>
        <p>
          {SITE_NAME} is a tool for finding out what moved in your market and what it may cost
          your business. To do that it has to know some things about you and your business. This
          page says what those things are, why they are kept, who else handles them, and what you
          can do about any of it. If something here is unclear, write to{" "}
          <a href={`mailto:${CONTACT_EMAIL}`} className="underline underline-offset-2">
            {CONTACT_EMAIL}
          </a>
          .
        </p>

        <Section title="What you give us">
          <ul className="list-disc space-y-1 ps-5">
            <li>
              <strong>An email address and a password.</strong> The password is stored as a salted
              scrypt hash, which cannot be turned back into the password. Nobody at {SITE_NAME}{" "}
              can read it.
            </li>
            <li>
              <strong>A business profile.</strong> Your company name, industry, the city and areas
              you operate in, roughly how many people work there, what you buy, who you buy it
              from, which companies you consider competitors, what you want from the product, and
              — if you choose to give it — how your monthly costs are split and roughly what they
              come to. Almost all of this is optional; the product is less useful without it, not
              broken.
            </li>
            <li>
              <strong>Your preferences.</strong> Which topics you follow, which keywords you
              watch, whether and when you want email, and which developments you have saved.
            </li>
          </ul>
        </Section>

        <Section title="What we make from it">
          <p>
            From the profile the application decides which published developments concern your
            business, estimates what each may cost you, and writes briefs about your market and
            your competitors. Those matches, estimates and briefs are kept against your account so
            the pages load and so a figure shown today can be explained tomorrow. It also records
            which emails were sent to you and whether they were delivered.
          </p>
        </Section>

        <Section title="Cookies and local storage">
          <p>
            One cookie, called <code>mg_session</code>, holds a signed session identifier so you
            stay signed in. It is marked HttpOnly (scripts cannot read it), SameSite (other sites
            cannot send it) and, in production, Secure (it travels only over HTTPS). It ends when
            you sign out, when you end the session from your settings, or when it expires. It is
            strictly necessary for the service and there is no consent banner because nothing
            here needs one: there are no analytics cookies, no advertising cookies and no
            third-party cookies of any kind.
          </p>
          <p>
            Your browser&apos;s local storage remembers two conveniences — whether you prefer light
            or dark mode, and whether you collapsed the sidebar — and its session storage
            remembers, until the tab closes, that you dismissed the reminder to complete your
            profile. None of the three is sent to us, and none is a cookie. There is no cookie
            banner because there is nothing optional to consent to; one will appear the day a
            non-essential cookie is added, and not before.
          </p>
        </Section>

        <Section title="Who else handles your data">
          <p>
            {SITE_NAME} does not sell, rent or trade personal data, and shows no advertising. It
            does rely on a small number of services to work, and each one sees only what its job
            needs:
          </p>
          <ul className="list-disc space-y-1 ps-5">
            <li>
              <strong>Groq</strong> (United States). Reads articles, judges whether a company is
              your competitor and writes briefs. It receives the published text in question
              together with the relevant parts of your business profile — your industry, what you
              buy, the names of companies you watch and, for cost estimates, your cost split. Your
              email address, password and session are never sent to a model.
            </li>
            <li>
              <strong>Google</strong> (United States; Gemini API). Reads what companies you watch
              have published and, when you press the button, searches for their latest public
              posts. On its unpaid tier it receives nothing from your profile, and it is not used
              at all for a business in the European Economic Area, Switzerland or the United
              Kingdom unless the operator has moved to the paid tier, as Google&apos;s terms
              require. Google&apos;s YouTube Data API reads the public uploads of companies you
              watch and receives nothing about you.
            </li>
            <li>
              <strong>Email delivery</strong>: {EMAIL_PROVIDER_REGION}. It receives your email
              address and the content of each message sent to you.
            </li>
            <li>
              <strong>Hosting</strong>: the application and its database run in {HOST_REGION}.
            </li>
          </ul>
          <p>
            Beyond these, personal data leaves {SITE_NAME} only if the law requires it or you ask
            for it.
          </p>
        </Section>

        <Section title="What we read about other people">
          <p>
            The product reads publicly published news, official notices, stock-exchange filings
            and the public web pages and channels of companies. It identifies itself honestly to
            every site it reads, obeys their robots rules and spaces its requests out. It stores
            headlines, sources, dates, links and its own summaries, and never republishes a
            publisher&apos;s text. It does not read private accounts or sign in anywhere on your
            behalf.
          </p>
        </Section>

        <Section title="How long it is kept">
          <p>
            For as long as you have an account. Signing out ends a session; the settings page
            lists every device signed in and can end the others. Turning email off stops every
            message; the unsubscribe link in any email does the same with one click and no
            sign-in.
          </p>
          <p>
            Settings, under Account and devices, has a button that deletes the account. It asks
            for your password, then removes the account and everything made from it at once:
            profile, companies, estimates, alerts, sessions. Nothing is kept back and there is no
            undo. If you cannot sign in, write to{" "}
            <a href={`mailto:${CONTACT_EMAIL}`} className="underline underline-offset-2">
              {CONTACT_EMAIL}
            </a>{" "}
            from the address on the account and it will be removed the same way.
          </p>
        </Section>

        <Section title="Your choices">
          <ul className="list-disc space-y-1 ps-5">
            <li>See and change everything in your profile from the settings page.</li>
            <li>Switch email off, change its hour, or unsubscribe from inside any message.</li>
            <li>End sessions on other devices.</li>
            <li>Ask for a copy of your data, a correction, or deletion, by email.</li>
          </ul>
        </Section>

        <Section title="How it is protected">
          <p>
            Traffic is encrypted in transit. Passwords are hashed with scrypt. Sessions are held
            server-side and can be revoked. Sign-in and registration are rate-limited, every
            change to your account requires a token a stranger cannot obtain, and secrets such as
            API keys live only on the server and are scrubbed from logs. No system is beyond
            compromise, and if one affecting your data is found you will be told.
          </p>
        </Section>

        <Section title="Where you are">
          <p>
            {SITE_NAME} is operated from Pakistan. It is offered in Pakistan and the Gulf
            states today, and is being prepared for the United Kingdom, Ireland, Australia, the
            United States and the European Union. Wherever you are, the principles on this page
            apply; where you are also decides which law does.
          </p>
          <ul className="list-disc space-y-1 ps-5">
            <li>
              <strong>European Economic Area and United Kingdom</strong> (GDPR and UK GDPR). The
              operator is the controller of the account data described above. The legal basis for
              handling it is the contract you enter by creating an account, and for the public
              news and company data the product reads, its legitimate interest in running the
              service. You have the rights of access, rectification, erasure, restriction,
              portability and objection, each exercisable from the settings page or by email,
              and the right to complain to your supervisory authority. Data leaves the EEA and
              UK when it goes to the processors listed above; the operator relies on their
              standard contractual clauses for those transfers. No personal data from other
              people&apos;s social posts — commenters&apos; names or handles — is stored for a
              business in these regions.
            </li>
            <li>
              <strong>Australia</strong> (Privacy Act 1988, Australian Privacy Principles). The
              information above is what is collected and why; you may access and correct it from
              the settings page or by email, and complain to the operator first and to the OAIC
              if unresolved. Disclosures overseas are to the processors listed above.
            </li>
            <li>
              <strong>United States</strong>. {SITE_NAME} does not sell or share personal
              information for advertising, and uses no tracking. Where a state law (California,
              Virginia, Colorado and others) gives you rights to know, delete or correct, the
              settings page and the contact address are how to exercise them, and no request is
              met with different treatment.
            </li>
            <li>
              <strong>Pakistan and the Gulf states</strong>. Data is handled under the law that
              applies in Pakistan, where the operator is, and in line with every principle on
              this page.
            </li>
          </ul>
        </Section>

        <Section title="Who this is for">
          <p>
            {SITE_NAME} is a business tool and is not directed at anyone under eighteen.
          </p>
        </Section>

        <Section title="Changes">
          <p>
            When this page changes, the date at the top changes with it. A change that affects
            what is collected or who sees it will also be mentioned in the product. The{" "}
            <Link href="/terms" className="underline underline-offset-2">
              terms of service
            </Link>{" "}
            set out the rest of the agreement.
          </p>
        </Section>
      </Prose>
    </PublicShell>
  );
}

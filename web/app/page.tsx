import type { Metadata } from "next";
import { cookies } from "next/headers";
import Image from "next/image";
import Link from "next/link";
import { redirect } from "next/navigation";

import { PublicShell } from "@/components/public-shell";
import { LANDING_MARKETS, landingMarket } from "@/lib/landing";
import { SESSION_COOKIE, SITE_DESCRIPTION, SITE_NAME, SITE_TAGLINE, absoluteUrl } from "@/lib/site";

export const metadata: Metadata = {
  title: { absolute: `${SITE_NAME} · ${SITE_TAGLINE}` },
  description: SITE_DESCRIPTION,
  alternates: { canonical: "/" },
};

/**
 * The front door.
 *
 * It used to redirect straight to the overview, which for a reader with a
 * session is right and for everyone else — a search engine, a link from a
 * colleague, somebody who typed the address — meant a bounce to the
 * sign-in page with no word about what they would be signing in to. So:
 * a session cookie goes on to the overview as before; anyone without one
 * gets the product described in the terms the product itself uses. Nothing
 * here claims a feature the sidebar does not have.
 *
 * The structured data says the same in the vocabulary search engines
 * read: a web application, what it is for, that it runs in a browser. No
 * ratings, no prices, no review counts — none exist, and inventing them is
 * the kind of markup that gets a site demoted rather than promoted.
 */
export default async function Home({
  searchParams,
}: {
  searchParams: Promise<{ market?: string }>;
}) {
  const jar = await cookies();
  if (jar.has(SESSION_COOKIE)) redirect("/overview");
  const market = landingMarket((await searchParams).market);

  const structured = {
    "@context": "https://schema.org",
    "@type": "SoftwareApplication",
    name: SITE_NAME,
    url: absoluteUrl("/"),
    description: SITE_DESCRIPTION,
    applicationCategory: "BusinessApplication",
    operatingSystem: "Web",
    areaServed: LANDING_MARKETS.filter((item) => item.open).flatMap((item) =>
      item.countries.map((code) => ({ "@type": "Country", identifier: code }))
    ),
  };

  return (
    <PublicShell wide>
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(structured).replace(/</g, "\\u003c") }}
      />

      <section className="py-8 sm:py-14">
        <h1 className="max-w-2xl font-serif text-h1-mobile font-semibold tracking-tight sm:text-h1">
          {SITE_TAGLINE}
        </h1>
        <p className="mt-5 max-w-xl text-body text-text-muted">
          MarketGrind reads your market&apos;s business press and official sources every day,
          keeps what concerns your business, and tells you what each change may cost you and
          what your competitors are doing about it.
        </p>
        <div className="mt-8 flex flex-wrap gap-3">
          <Link
            href="/register"
            className="rounded-control bg-primary px-4 py-2 text-body font-medium text-on-primary hover:bg-primary/90"
          >
            Create an account
          </Link>
          <Link
            href="/login"
            className="rounded-control border border-border bg-surface px-4 py-2 text-body hover:bg-sunken"
          >
            Sign in
          </Link>
        </div>
      </section>

      {/* ------------------------------------------------------ the markets */}
      <section aria-labelledby="markets" className="border-t border-border py-10">
        <h2 id="markets" className="text-min font-medium tracking-[0.12em] text-text-muted uppercase">
          Your market
        </h2>
        <nav aria-label="Markets" className="mt-4 flex flex-wrap gap-2">
          {LANDING_MARKETS.map((item) => (
            <Link
              key={item.key}
              href={item.key === "pk" ? "/" : `/?market=${item.key}`}
              aria-current={item.key === market.key ? "true" : undefined}
              scroll={false}
              className={
                "min-h-10 rounded-control border px-3 py-2 text-small transition-colors duration-150 " +
                (item.key === market.key
                  ? "border-primary bg-primary text-on-primary"
                  : "border-border bg-surface text-text-muted hover:bg-sunken hover:text-text")
              }
            >
              {item.label}
            </Link>
          ))}
        </nav>
        <p className="mt-4 max-w-2xl text-body text-text-muted">{market.note}</p>
        {market.open ? (
          <p className="mt-2 max-w-2xl text-small text-text-subtle">
            Read today, among others: {market.sources.join(", ")}.
          </p>
        ) : (
          <p className="mt-2 max-w-2xl text-small text-text-subtle">
            Not open for sign-up yet. Nothing is promised until its sources are verified.
          </p>
        )}
      </section>

      {/* ---------------------------------------------------- the product */}
      <section aria-labelledby="looks-like" className="border-t border-border py-10">
        <h2 id="looks-like" className="text-min font-medium tracking-[0.12em] text-text-muted uppercase">
          What it looks like
        </h2>
        <p className="mt-4 max-w-2xl text-small text-text-subtle">
          Today, for a Lahore courier business, captured from the application on 18 December 2026.
          The headlines are real items from the feed; nothing on the page was edited.
        </p>
        <div className="mt-4 overflow-hidden rounded-card border border-border">
          <Image
            src="/screenshots/today-light.png"
            alt="The Today page: items that need attention, the companies watched and a chart of items by topic."
            width={1280}
            height={800}
            className="theme-light-only h-auto w-full"
            priority={false}
          />
          <Image
            src="/screenshots/today-dark.png"
            alt="The Today page in dark mode: items that need attention, the companies watched and a chart of items by topic."
            width={1280}
            height={800}
            className="theme-dark-only h-auto w-full"
            priority={false}
          />
        </div>
      </section>

      <section aria-labelledby="what-you-get" className="border-t border-border py-10">
        <h2 id="what-you-get" className="text-min font-medium tracking-[0.12em] text-text-muted uppercase">
          What you get
        </h2>
        <dl className="mt-6 grid gap-x-10 gap-y-8 sm:grid-cols-2">
          <Feature title="A feed about your business">
            Developments from your market&apos;s news and official sources, filtered to your
            industry, your city, the materials you buy and the companies you watch. Each one carries the headline, the
            source, the date, a link and our own summary — never the publisher&apos;s text.
          </Feature>
          <Feature title="The prices you buy">
            Figures printed in an article and checked against its text before they are stored:
            fuel, cotton, polyester, the exchange rate, and whatever else your business depends
            on. Nothing is estimated and nothing is smoothed.
          </Feature>
          <Feature title="What it may cost you">
            Each change is worked through your own cost profile and shown as a range, with the
            assumptions written out. Estimates are based on your profile and public figures,
            not financial advice.
          </Feature>
          <Feature title="What your competitors are doing">
            Their press coverage, their stock-exchange filings where they are listed, the
            notices on their own websites and the public channels they post to, gathered
            into one timeline.
          </Feature>
          <Feature title="A morning email">
            A digest at the hour you choose, and an immediate alert for anything urgent.
            Both can be switched off, and every message carries a one-click unsubscribe.
          </Feature>
          <Feature title="Honest about what it does not know">
            Where nothing has been published, the page says so rather than filling the space.
            A figure without a source is not shown; a range is never collapsed to a midpoint.
          </Feature>
        </dl>
      </section>

      <section className="border-t border-border py-10">
        <h2 className="text-min font-medium tracking-[0.12em] text-text-muted uppercase">
          Built for
        </h2>
        <p className="mt-4 max-w-2xl text-body text-text-muted">
          Owners and managers of small and mid-sized businesses — manufacturers, couriers,
          builders, traders, retailers — who need to know what moved before it reaches their
          costs, and who would rather read one page a morning than twelve newspapers.
        </p>
      </section>
    </PublicShell>
  );
}

function Feature({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-body font-semibold tracking-tight">{title}</dt>
      <dd className="mt-1.5 text-body leading-relaxed text-text-muted">{children}</dd>
    </div>
  );
}

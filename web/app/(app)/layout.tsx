import type { Metadata } from "next";

import { AppGate } from "@/components/app-gate";
import { ServiceWorker } from "@/components/service-worker";

/**
 * The layout of everything behind a sign-in.
 *
 * It renders the gate — the component that asks `/api/v1/me` who is here
 * and sends a stranger to sign in — and otherwise exists for one line of
 * metadata: these pages are a reader's own business and are not to be
 * indexed. A crawler never gets past the gate, but a crawler told nothing
 * will still record the URL as an error; told `noindex`, it records
 * nothing. robots.txt says the same thing in its own language.
 *
 * The page title is set on the client from the sidebar's labels (see
 * `lib/page-title.ts`); the template here is what it reads underneath.
 */
export const metadata: Metadata = {
  robots: { index: false, follow: false, nocache: true },
};

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <AppGate>
      <ServiceWorker />
      {children}
    </AppGate>
  );
}

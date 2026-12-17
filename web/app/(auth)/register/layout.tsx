import type { Metadata } from "next";

/** Metadata only; see `login/layout.tsx` for why it lives here. */
export const metadata: Metadata = {
  title: "Create an account",
  description:
    "Create a MarketGrind account: an email address and a password, then a few questions about your business so the feed can be about you.",
  alternates: { canonical: "/register" },
};

export default function RegisterLayout({ children }: { children: React.ReactNode }) {
  return children;
}

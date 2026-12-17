import type { Metadata } from "next";

/**
 * Metadata only. The page itself is a client component (it reads the
 * `next` query parameter), and a client component cannot export metadata;
 * a layout beside it can, and this one does nothing else.
 */
export const metadata: Metadata = {
  title: "Sign in",
  description: "Sign in to MarketGrind to see what moved in your market and what it costs you.",
  alternates: { canonical: "/login" },
};

export default function LoginLayout({ children }: { children: React.ReactNode }) {
  return children;
}

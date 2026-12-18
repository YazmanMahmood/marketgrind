import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Weekly brief",
  robots: { index: false, follow: false },
};

export default function SharedBriefLayout({ children }: { children: React.ReactNode }) {
  return children;
}

import type { Metadata } from "next";

import { StyleGuide } from "@/components/style-guide";

/**
 * Every component, every state, both themes. For the people building the
 * product; a crawler is told to leave it alone.
 */
export const metadata: Metadata = {
  title: "Style guide",
  robots: { index: false, follow: false },
};

export default function StyleGuidePage() {
  return <StyleGuide />;
}

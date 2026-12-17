import type { MetadataRoute } from "next";

import { PRIVATE_PREFIXES, absoluteUrl } from "@/lib/site";

/**
 * What a crawler may read: the landing page, sign-in, registration and the
 * two policies. Everything a reader sees after signing in is their own
 * business and is named here so a search engine does not try, fail and
 * report the failure.
 */
export default function robots(): MetadataRoute.Robots {
  return {
    rules: {
      userAgent: "*",
      allow: "/",
      disallow: [...PRIVATE_PREFIXES],
    },
    sitemap: absoluteUrl("/sitemap.xml"),
  };
}

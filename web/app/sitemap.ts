import type { MetadataRoute } from "next";

import { PUBLIC_ROUTES, absoluteUrl } from "@/lib/site";

/**
 * The five public pages. No `lastModified`: the value would be the build
 * time, which says nothing about when the page's words last changed, and
 * a sitemap that lies about freshness is treated as one that lies.
 */
export default function sitemap(): MetadataRoute.Sitemap {
  return PUBLIC_ROUTES.map((path) => ({
    url: absoluteUrl(path),
    changeFrequency: path === "/" ? "monthly" : "yearly",
    priority: path === "/" ? 1 : path === "/register" ? 0.8 : 0.5,
  }));
}

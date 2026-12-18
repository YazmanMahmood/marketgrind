"use client";

import { Badge } from "@/components/ui/primitives";
import { INDUSTRIES } from "@/lib/onboarding-schema";
import { samplesFor } from "@/lib/onboarding-samples";

/**
 * The onboarding preview: what the feed will look like, as the form is
 * answered. Every item is an example and the panel says so in its first
 * line; nothing here is the reader's feed, and nothing carries a figure.
 * The city and the competitors they type are shown back so the reader can
 * see what their answers will do.
 */
export function OnboardingPreview({
  industry,
  country,
  city,
  competitors,
}: {
  industry?: string | null;
  country?: string | null;
  city?: string | null;
  competitors?: string | null;
}) {
  const items = samplesFor(industry);
  const sector = INDUSTRIES.find((item) => item.value === industry)?.label;
  const names = (competitors ?? "")
    .split(",")
    .map((name) => name.trim())
    .filter(Boolean)
    .slice(0, 6);

  return (
    <aside
      aria-label="Preview of your feed"
      className="mt-6 rounded-card border border-border bg-surface p-4 lg:sticky lg:top-6 lg:mt-0"
    >
      <p className="text-overline uppercase text-text-subtle">Preview</p>
      <p className="mt-1 text-small text-text-muted">
        Examples, not your feed. They show the kind of item a business
        {sector ? ` in ${sector.toLowerCase()}` : " like yours"}
        {city ? ` in ${city}` : ""} is sent.
      </p>
      <ul className="mt-3 divide-y divide-border">
        {items.map((item) => (
          <li key={item.title} className="py-2.5">
            <div className="flex items-center gap-2">
              <Badge>Example</Badge>
              <span className="text-min text-text-subtle">{item.topic}</span>
            </div>
            <p className="mt-1 text-body font-semibold text-text">{item.title}</p>
            <p className="text-small text-text-muted">{item.why}</p>
          </li>
        ))}
      </ul>
      {names.length > 0 && (
        <div className="mt-3 border-t border-border pt-3">
          <p className="text-overline uppercase text-text-subtle">You will watch</p>
          <ul className="mt-1.5 flex flex-wrap gap-1.5">
            {names.map((name) => (
              <li key={name}>
                <Badge>{name}</Badge>
              </li>
            ))}
          </ul>
        </div>
      )}
      {country && <p className="mt-3 text-min text-text-subtle">News from your market follows your country choice.</p>}
    </aside>
  );
}

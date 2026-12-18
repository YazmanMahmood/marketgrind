/**
 * What a feed looks like, by industry, for the onboarding preview.
 *
 * These are examples and are shown as examples: the panel that draws them
 * says so above them, and none carries a figure, a date or a source,
 * because a made-up number beside a real-looking headline is exactly the
 * thing this product must never show. They are the kinds of item a
 * business in each industry is sent, written once, by hand, here.
 */

export interface SampleItem {
  title: string;
  why: string;
  topic: string;
}

const GENERAL: SampleItem[] = [
  { title: "Fuel prices revised for the next fortnight", why: "Because fuel reaches every business.", topic: "Fuel" },
  { title: "Central bank announces its policy rate decision", why: "Because you borrow or are owed money.", topic: "Interest rate" },
  { title: "Customs duty changed on imported inputs", why: "Because you import some of what you buy.", topic: "Import duty" },
];

export const SAMPLES: Record<string, SampleItem[]> = {
  construction: [
    { title: "Cement makers announce a price revision", why: "Because you buy cement.", topic: "Commodity prices" },
    { title: "Steel bar prices move with scrap imports", why: "Because you buy steel.", topic: "Commodity prices" },
    { title: "Development budget for road projects approved", why: "Because it affects construction, your sector.", topic: "Tenders" },
  ],
  logistics: [
    { title: "Diesel price revised for the next fortnight", why: "Because you buy diesel.", topic: "Fuel" },
    { title: "Highway closed for a protest", why: "Because you operate in this city.", topic: "Road closure" },
    { title: "Port handling charges revised", why: "Because it affects logistics, your sector.", topic: "Supply disruption" },
  ],
  food_agriculture: [
    { title: "Flour prices rise in local markets", why: "Because you buy flour.", topic: "Commodity prices" },
    { title: "Cooking oil importers warn of higher landed cost", why: "Because you buy cooking oil.", topic: "Commodity prices" },
    { title: "Food authority inspections announced in your city", why: "Because you operate in this city.", topic: "Regulation" },
  ],
  textile: [
    { title: "Cotton arrivals fall behind last season", why: "Because you buy cotton.", topic: "Commodity prices" },
    { title: "Gas supply to industry curtailed", why: "Because it affects textiles, your sector.", topic: "Energy" },
    { title: "Export rebate scheme revised", why: "Because you export.", topic: "Tax" },
  ],
  manufacturing: [
    { title: "Industrial electricity tariff revised", why: "Because you buy electricity.", topic: "Energy" },
    { title: "Import duty changed on raw materials", why: "Because you import some of what you buy.", topic: "Import duty" },
    { title: "A competitor announces a new plant", why: "Because you watch this company.", topic: "Competitor" },
  ],
  retail: [
    { title: "Sales tax change on packaged goods", why: "Because it affects retail, your sector.", topic: "Tax" },
    { title: "Courier rates revised after fuel change", why: "Because you deliver to customers.", topic: "Fuel" },
    { title: "A competitor opens in your city", why: "Because you watch this company.", topic: "Competitor" },
  ],
};

/** Three examples for this industry, or the general three. */
export function samplesFor(industry: string | null | undefined): SampleItem[] {
  return (industry && SAMPLES[industry]) || GENERAL;
}

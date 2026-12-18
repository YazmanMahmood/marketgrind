/**
 * What the landing page says about each market, and nothing it cannot back.
 *
 * The source names are the enabled sources in `config/sources.yaml` for
 * each launched market, written out by hand; `tests/test_countries.py`
 * reads this file and fails if a name here is not an enabled source for
 * that market, so the page cannot advertise a feed we do not collect.
 * Markets being prepared are listed as being prepared, with no sources and
 * no promises.
 */

export interface LandingMarket {
  key: string;
  label: string;
  /** Country codes, for the parity test. */
  countries: string[];
  open: boolean;
  /** Enabled sources, by their configured names. Empty when not open. */
  sources: string[];
  /** One honest sentence about what a reader here gets today. */
  note: string;
}

export const LANDING_MARKETS: LandingMarket[] = [
  {
    key: "pk",
    label: "Pakistan",
    countries: ["PK"],
    open: true,
    sources: [
      "Dawn",
      "Business Recorder",
      "The Express Tribune",
      "The News International",
      "The Nation",
      "Pakistan Bureau of Statistics",
    ],
    note: "The longest-running market: national business press, official statistics and trade bodies, read every day.",
  },
  {
    key: "gulf",
    label: "Gulf states",
    countries: ["SA", "AE", "QA", "OM", "KW", "BH"],
    open: true,
    sources: [
      "Saudi Gazette",
      "Emirates 24|7",
      "Doha News",
      "Times of Oman",
      "Times Kuwait",
      "News of Bahrain",
    ],
    note: "One English-language business source per country today, matched to your own market.",
  },
  {
    key: "soon",
    label: "UK, Ireland, Australia, US, EU",
    countries: [],
    open: false,
    sources: [],
    note: "Being prepared. Money, dates and clocks already follow these markets; sign-up opens for each once its sources are verified.",
  },
];

export function landingMarket(key: string | null | undefined): LandingMarket {
  return LANDING_MARKETS.find((market) => market.key === key) ?? LANDING_MARKETS[0];
}

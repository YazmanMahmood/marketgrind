/**
 * The shapes the Python API returns.
 *
 * Hand-written to match `app/api/v1/schemas.py`, and `npm run check:api`
 * compares these names against the live OpenAPI document so the two cannot
 * drift silently. Generating them would also work; writing them keeps the
 * comments, and the comments are where the rules live.
 *
 * Two conventions carried over from the backend and worth repeating here,
 * because a TypeScript developer will otherwise reasonably assume otherwise:
 *
 *   - **A range is two numbers.** Nothing in this API returns a midpoint. The
 *     width is the honest uncertainty, and a component that averages the ends
 *     is making a claim the backend refused to make.
 *   - **Percentages are fractions.** `pctLow: 0.0123` is 1.23%. Format at the
 *     edge; never store a formatted string.
 */

export interface Business {
  industry: string | null;
  industryLabel: string | null;
  businessType: string | null;
  /**
   * The market this business is in. ISO 3166-1 alpha-2 and ISO 4217, with
   * the display name and symbol alongside so formatting money needs no
   * second request and no country table in the browser.
   */
  country: string;
  countryName: string | null;
  currency: string;
  currencySymbol: string | null;
  /** BCP 47 tag the numbers follow, and "dmy" or "mdy" for dates. */
  locale: string;
  dateOrder: "dmy" | "mdy";
  /** The IANA zone this business keeps its hours in. */
  timezone: string | null;
  /** Every market this business follows, its own first. */
  markets: string[];
  primaryCity: string | null;
  description: string | null;
  /** What this business is exposed to. Decides which charts it may see. */
  commodities: string[];
  hasCostProfile: boolean;
  onboarded: boolean;
}

export interface Me {
  id: number;
  email: string;
  fullName: string;
  companyName: string | null;
  isAdmin: boolean;
  /** Goes back in an `X-CSRF-Token` header on every mutating request. */
  csrfToken: string;
  business: Business | null;
}

/**
 * What a successful sign-in or registration returns.
 *
 * `next` is the server's decision about where this person belongs — the
 * onboarding form if their business profile is unfinished, otherwise where
 * they were heading before they were asked to sign in. The browser navigates
 * to it rather than choosing it, because where a redirect may point is a
 * security question: an unchecked `?next=` on a login page is a phishing
 * tool, and the check lives on the server.
 */
export interface SessionStarted {
  ok: boolean;
  /** Goes straight into the client's cache, saving a call to `/me`. */
  csrfToken: string;
  next: string;
}

/**
 * One industry, and what a business in it buys.
 *
 * Served rather than duplicated in TypeScript. `markets.ts` carries the only
 * mirror of a Python table in this codebase and pays for it with a test that
 * parses the file; one copy over the wire cannot drift at all.
 */
export interface IndustryOption {
  value: string;
  label: string;
  /** What the extractor matches a price move against. A tick here is the
   *  difference between a fuel revision being priced for this reader and
   *  being filed under "we cannot estimate this". */
  commodities: string[];
}

/** A city the form can offer, and the areas inside it. */
export interface GeoCity {
  name: string;
  areas: string[];
}

export interface GeoCountry {
  code: string;
  name: string;
  /** "PKR (Rs)", for a form that confirms the currency. */
  currency: string;
  cities: GeoCity[];
}

/**
 * Everything onboarding offers as a choice instead of a box to type in.
 * Served by `GET /api/v1/geo` from app/geo.py, so there is one copy.
 */
export interface Geo {
  countries: GeoCountry[];
  subIndustries: Record<string, string[]>;
  customerTypes: string[];
  challenges: string[];
}

/* -- settings -------------------------------------------------------------- */

/** A value and the words to show for it. The labels come from the server
 *  because the enums do; a copy held here is one that goes stale. */
export interface Choice {
  value: string;
  label: string;
}

/**
 * One live sign-in.
 *
 * `current` is which of them is reading this page. Without it the list is a
 * row of near-identical lines with no way to tell which one to keep.
 */
export interface ActiveSession {
  id: string;
  createdAt: string;
  lastSeenAt: string | null;
  ipAddress: string | null;
  userAgent: string | null;
  current: boolean;
}

export interface BriefItem {
  title: string;
  why: string;
}

/**
 * Our reading of a business, before anybody has agreed to it.
 *
 * `awaitingReview` is the point of the shape. Nothing here affects what the
 * user is sent until they tick a box and accept it, and the page has to be
 * able to say so rather than presenting a model's guesses as findings.
 */
export interface Brief {
  summary: string | null;
  commodities: string[];
  keywords: string[];
  risks: BriefItem[];
  opportunities: BriefItem[];
  awaitingReview: boolean;
  generatedAt: string | null;
}

export interface EmailSettings {
  digestEnabled: boolean;
  immediateAlertsEnabled: boolean;
  digestHour: number;
  digestFrequency?: "daily" | "weekly";
  digestWeekday?: number;
  /** Null: every section. */
  digestSections?: string[] | null;
  sectionChoices?: Array<{ key: string; label: string }>;
  quietStart?: number | null;
  quietEnd?: number | null;
  /** The IANA zone the hour is read in, how to name it, and the zones this
   *  business may choose from (its country's; several for the US and
   *  Australia). */
  timezone: string;
  timezoneLabel: string;
  timezoneChoices: string[];
  /** Why we are not writing to them, when we are not. "bounced" is the
   *  address being broken and is not clearable from this page. */
  suppressedReason: string | null;
}

export interface Interests {
  topics: Choice[];
  chosenTopics: string[];
  commonCities: string[];
  chosenCities: string[];
}

export interface BusinessSettings {
  fullName: string;
  companyName: string | null;
  phone: string | null;
  industry: string | null;
  size: string | null;
  revenueRange: string | null;
  mainProducts: string | null;
  mainMaterials: string | null;
  /** The home market, and the other markets this business follows. */
  country: string;
  markets: string[];
  marketChoices: Choice[];
}

/** Every figure the impact estimator works from. Nulls are real answers:
 *  "we have not asked you" is not the same as "nothing". */
export interface CostProfile {
  pctRawMaterials: number;
  pctFuelTransport: number;
  pctEnergy: number;
  pctLabour: number;
  pctOther: number;
  pctImportedMaterials: number;
  pctUsdExposure: number;
  monthlyRevenue: number | null;
  borrowings: number | null;
  hasForeignDebt: boolean;
  currency: string;
}

export interface Settings {
  email: EmailSettings;
  interests: Interests;
  business: BusinessSettings;
  costs: CostProfile;
  industries: Choice[];
  sizes: Choice[];
  revenueRanges: Choice[];
  sessions: ActiveSession[];
  brief: Brief | null;
  /** Whether a reading can be asked for at all. Without a key the button
   *  would fail rather than do nothing, so the page says why instead. */
  briefAvailable: boolean;
}

export interface Source {
  id?: number | null;
  name: string;
  tier?: string | null;
  tierLabel?: string | null;
  country?: string | null;
  lastSuccessAt?: string | null;
  domain: string | null;
  credibility: number | null;
}

/** A figure read out of an article and checked against its text. */
export interface Fact {
  id: number;
  commodity: string | null;
  direction: string | null;
  magnitude: number | null;
  unit: string | null;
  previousValue: number | null;
  newValue: number | null;
  effectiveDate: string | null;
  /** The sentence it was read from. Shown with the figure, always. */
  evidence: string | null;
}

export interface Impact {
  estimated: boolean;
  /** Why not, in words the reader can act on. Shown instead of a figure. */
  unestimableReason: string | null;
  /** Fractions of monthly cost. 0.0123 is 1.23%. */
  pctLow: number | null;
  pctHigh: number | null;
  /**
   * The same estimate in money, denominated in `currency` — never assume
   * rupees. The currency is the one the estimate was stored with, which may
   * differ from the business's current one if they have since changed it.
   */
  amountLow: number | null;
  amountHigh: number | null;
  /** ISO 4217. Always present, so a figure is never shown bare. */
  currency: string;
  confidence: string | null;
  timeHorizon: string | null;
  effectChannel: string | null;
  explanation: string | null;
  /** Always shown. An estimate without its assumptions is not honest. */
  assumptions: string[];
  actions: string[];
  formulaVersion: string | null;
}

/** One item across cities (`/api/v1/city-prices`). */
export interface CityPrices {
  collectedOn: string | null;
  items: string[];
  item: string | null;
  unit: string | null;
  currency: string;
  rows: Array<{ city: string; low: number; average: number; high: number }>;
  yourCity: string | null;
  sourceName: string;
  releaseUrl: string | null;
  fileUrl: string | null;
  note: string | null;
}

/** When the reader's data last changed (`/api/v1/freshness`). */
export interface Freshness {
  sourcesCheckedAt: string | null;
  feedUpdatedAt: string | null;
  pricesUpdatedAt: string | null;
}

/** A note and tags (`/api/v1/events/:id/note`, `/api/v1/competitors/:id/note`). */
export interface NoteData {
  note: string | null;
  tags: string[];
}

/** Something a teammate shared (`/api/v1/shares`). */
export interface SharedItem {
  id: number;
  fromEmail: string;
  title: string;
  href: string;
  comment: string | null;
  createdAt: string;
  read: boolean;
}

/** Open tenders matched to the business (`/api/v1/tenders`). */
export interface Tenders {
  items: Array<{
    id: number;
    country: string;
    source: string;
    title: string;
    buyer: string | null;
    category: string | null;
    url: string;
    closesAt: string;
    daysLeft: number;
    matchedTerm: string;
    watching: boolean;
    valueAmount: number | null;
    valueCurrency: string | null;
  }>;
  coverage: Array<{ country: string; source: string | null; note: string | null }>;
  terms: string[];
}

/** Official regulations (`/api/v1/regulations`). */
export interface Regulation {
  id: number;
  country: string;
  source: string;
  number: string;
  title: string;
  summary: string | null;
  url: string;
  issuedOn: string | null;
  effectiveOn: string | null;
  sectors: string[];
}

export interface Regulations {
  items: Regulation[];
  coverage: Array<{ country: string; source: string | null; licence: string | null; note: string | null }>;
}

/** Mutes and per-rule feedback weights (`/api/v1/relevance`). */
export interface Relevance {
  mutes: Array<{ id: number; kind: "topic" | "source" | "company"; label: string; createdAt: string }>;
  rules: Array<{
    reason: string;
    label: string;
    useful: number;
    notRelevant: number;
    weight: number;
    turnedDown: boolean;
  }>;
  minVotes: number;
  turnDownBelow: number;
}

/** A feed search kept by name (`/api/v1/saved-searches`). */
export interface SavedSearch {
  id: number;
  name: string;
  query: string | null;
  filters: Record<string, string>;
}

/** Browser notifications (`/api/v1/push`). */
export interface PushStatus {
  available: boolean;
  publicKey: string | null;
  browsers: number;
}

/** The person's Telegram channel (`/api/v1/telegram`). */
export interface TelegramStatus {
  available: boolean;
  connected: boolean;
  botLink: string | null;
  code: string | null;
  codeExpiresAt: string | null;
}

/** Who reads this business (`/api/v1/team`). */
export interface Team {
  ownerEmail: string;
  youAre: "owner" | "member";
  members: Array<{ id: number; email: string; name: string | null }>;
  invites: Array<{ id: number; email: string; expiresAt: string }>;
  audit: Array<{ at: string; who: string; action: string; detail: Record<string, unknown> }>;
}

/** The weekly brief (`/api/v1/brief/weekly`). */
export interface WeeklyBrief {
  business: string;
  weekEnding: string;
  currency: string;
  items: Array<{
    articleId: number;
    title: string;
    why: string;
    urgent: boolean;
    source: string | null;
    publishedAt: string | null;
  }>;
  exposureLow: number;
  exposureHigh: number;
  priced: number;
  canPrice: boolean;
  totalItems: number;
  urgentCount: number;
  upcoming: CalendarEvent[];
  sharedUntil: string | null;
  /** The owner's copy only: when the newest share link expires, while one may be live. */
  linkLiveUntil?: string | null;
}

/** A hypothetical priced by the same formula as a real estimate. */
export interface WhatIf {
  scenarios: Array<{ key: string; label: string; unit: string }>;
  commodities: string[];
  impact: Impact | null;
}

/** A threshold on a tracked price (`/api/v1/price-watches`). */
export interface PriceWatch {
  id: number;
  commodity: string;
  unit: string | null;
  direction: "above" | "below";
  threshold: number;
  active: boolean;
  createdAt: string;
  triggeredAt: string | null;
  triggeredValue: number | null;
  triggeredArticleId: number | null;
}

/** One scheduled event from an official calendar (`GET /api/v1/calendar`). */
export interface CalendarEvent {
  country: string;
  kind: string;
  kindLabel: string;
  title: string;
  date: string;
  sourceName: string;
  sourceUrl: string;
  verifiedOn: string;
  note: string | null;
}

export interface CalendarAnswer {
  days: number;
  items: CalendarEvent[];
  marketsWithoutCalendar: string[];
}

/** One thing the command palette can jump to (`GET /api/v1/search`). */
export interface SearchHit {
  kind: "company" | "price" | "item";
  label: string;
  href: string;
  detail: string | null;
}

export interface SearchResults {
  q: string;
  companies: SearchHit[];
  prices: SearchHit[];
  items: SearchHit[];
}

export interface MarketEvent {
  id: number;
  title: string;
  summary: string | null;
  url: string;
  publishedAt: string | null;
  topic: string | null;
  category: string | null;
  urgency: string | null;
  source: Source | null;
  /** Why this reached this reader, as a sentence. Never a code. */
  why: string;
  matchReason: string | null;
  matchedValue: string | null;
  read: boolean;
  saved: boolean;
  /** The reader's verdict on this item. */
  feedback?: "useful" | "not_relevant" | null;
  /** The team's note and tags on this item. */
  note?: string | null;
  tags?: string[];
  /** Matched after the reader's last visit. */
  isNew?: boolean;
  facts: Fact[];
  impact: Impact | null;
  /**
   * Why this matters to a business of the reader's kind, when a reading
   * exists and says something. Shared by every reader in the same industry,
   * type and country; nothing of the reader's own went into it. `label` is
   * the sentence to print beside it, always.
   */
  implication: Implication | null;
}

export interface Implication {
  whyItMatters: string;
  whatToWatch: string | null;
  suggestedActions: string[];
  /** Ids of this article's facts the reading rested on. */
  basis: number[];
  confidence: string;
  label: string;
}

/**
 * The answer to "Check latest posts" on a competitor: a live Google search
 * through Gemini, shown to this reader and stored nowhere. `origin` says
 * whether a link was among the search results or is the model's own;
 * `searchSuggestionsHtml` is Google's block, rendered as returned.
 */
export interface LatestPost {
  platform: string;
  platformLabel: string;
  url: string;
  account: string | null;
  text: string;
  publishedAt: string | null;
  byCompany: boolean;
  origin: "search" | "model" | string;
  originLabel: string;
}

export interface LatestPosts {
  companyId: number;
  checkedAt: string | null;
  posts: LatestPost[];
  summary: string;
  summaryLabel: string;
  searchSuggestionsHtml: string | null;
  searchQueries: string[];
  limitation: string;
  limited: boolean;
}

export interface Feed {
  items: MarketEvent[];
  total: number;
  offset: number;
  limit: number;
}

/**
 * A company the reporting named, grouped across articles. Nothing inferred:
 * a count, two dates, the latest article, and whether this reader already
 * watches it.
 */
export interface CompanyEntry {
  key: string;
  name: string;
  mentions: number;
  firstSeen: string | null;
  lastSeen: string | null;
  latestArticleId: number | null;
  latestTitle: string | null;
  latestSource: string | null;
  trackedId: number | null;
  relationship: string | null;
}

export interface Companies {
  items: CompanyEntry[];
  /** "mine": in reporting that concerns this reader; "all": everyone named. */
  scope: "mine" | "all" | string;
  windowDays: number;
  windowChoices: number[];
  q: string | null;
}

export interface EvidenceItem {
  index: number;
  companyId: number;
  company: string;
  source: "article" | "post" | "notice" | string;
  kind: string;
  headline: string;
  evidence: string | null;
  occurredOn: string | null;
  url: string;
  verification: string;
}

export interface CompetitorRow {
  companyId: number;
  name: string;
  relationship: string;
  scale: string;
  mentions: number;
  developments: number;
  findings: number;
  notices: number;
  kinds: Record<string, number>;
  latest: string | null;
}

export interface Move {
  text: string;
  /** Evidence numbers. Never empty: an uncited move was demoted to a gap. */
  refs: number[];
}

export interface CompanyBrief {
  companyId: number | null;
  name: string;
  summary: string;
  moves: Move[];
  pressure: "low" | "medium" | "high" | string | null;
  why: string;
}

/**
 * The watchlist as a whole. The matrix and evidence are always served; the
 * brief only once written, and every move in it cites evidence by number.
 */
export interface CompetitiveAnalysis {
  windowDays: number;
  windowChoices: number[];
  rows: CompetitorRow[];
  items: EvidenceItem[];
  briefs: CompanyBrief[];
  overall: string;
  gaps: string[];
  written: boolean;
  modelAvailable: boolean;
  limitation: string;
}

export interface MarketEvidence {
  index: number;
  articleId: number;
  title: string;
  sourceName: string | null;
  publishedAt: string | null;
  topic: string | null;
  urgency: string | null;
  summary: string | null;
  why: string;
  figures: string[];
  /** "0.5% – 1.2% of monthly cost" when the estimator priced it. */
  band: string | null;
}

export interface Cited {
  title: string;
  text: string;
  /** Evidence numbers. Never empty: an uncited claim was demoted to a gap. */
  refs: number[];
}

export interface MarketAnalysis {
  windowDays: number;
  windowChoices: number[];
  items: MarketEvidence[];
  themes: Cited[];
  effects: Cited[];
  watch: Cited[];
  overall: string;
  gaps: string[];
  written: boolean;
  modelAvailable: boolean;
  limitation: string;
}

export interface AlertItem {
  articleId: number;
  title: string;
}

/** One email the product sent this reader: what, when, whether it arrived. */
export interface Alert {
  id: number;
  kind: "immediate" | "digest" | "weekly" | string;
  subject: string | null;
  itemCount: number;
  status: string;
  sentAt: string | null;
  items: AlertItem[];
}

export interface Alerts {
  items: Alert[];
  total: number;
  emailEnabled: boolean;
  digestHour: number | null;
}

/** When the next digest goes, in the product's timezone, or why it will not. */
export interface NewsletterSchedule {
  enabled: boolean;
  hour: number;
  /** ISO 8601 with the reader's own offset; null when nothing will be sent. */
  nextAt: string | null;
  suppressed: boolean;
  suppressedReason: string | null;
  /** The zone the hour is read in: "Asia/Karachi (PKT)". */
  timezone: string;
  timezoneLabel: string;
}

/** The digest as it would go now, rendered by the email templates. */
export interface NextIssue {
  subject: string;
  itemCount: number;
  urgentCount: number;
  findingCount: number;
  html: string;
  windowDays: number;
}

/** One newsletter that went, or failed to. */
export interface Issue {
  id: number;
  subject: string | null;
  status: string;
  sentAt: string | null;
  itemCount: number;
}

export interface Newsletters {
  schedule: NewsletterSchedule;
  next: NextIssue | null;
  issues: Issue[];
  total: number;
}

/**
 * One publication the product reads, in a reader's terms. `state` is one of
 * reading | quiet | failing | unreachable | not_yet_read | off. `published`
 * is everything it put out in the window; `reached` is how much of that
 * matched this reader. No credibility figure, on purpose.
 */
export interface SourceEntry {
  id: number;
  name: string;
  domain: string;
  tier: string;
  category: string;
  language: string;
  method: string;
  state: string;
  lastNewItemAt: string | null;
  published: number;
  reached: number;
  latestArticleId: number | null;
  latestTitle: string | null;
  latestPublishedAt: string | null;
}

export interface Sources {
  items: SourceEntry[];
  summary: { total: number; collecting: number; quiet: number; reachedFrom: number };
  windowDays: number;
  windowChoices: number[];
  silentAfterDays: number;
}

/**
 * One of the matcher's six rules as this reader's: what it watches, how
 * often it fired in the window, and which values fired most. `editAt` is
 * where its inputs are changed; null means on the monitoring page itself.
 */
export interface MonitoringRule {
  reason: "company" | "dependency" | "city" | "industry" | "keyword" | "topic" | string;
  terms: string[];
  defaultTerms: string[];
  matched: number;
  top: Array<{ value: string; count: number }>;
  editAt: string | null;
}

export interface Monitoring {
  rules: MonitoringRule[];
  total: number;
  windowDays: number;
  windowChoices: number[];
  keywordsText: string;
  industryLabel: string;
}

export interface KeywordsSaved {
  terms: string[];
  matched: number;
  message: string;
}

/** A past issue read again: rebuilt from its record, and `note` says what that leaves out. */
export interface RebuiltIssue {
  issue: Issue;
  html: string;
  note: string;
  missing: number;
}

export interface Disruption {
  companyId: number;
  companyName: string;
  notice: CompanyNotice;
}

/**
 * What is working in the reader's favour. Savings are the impact ledger's
 * saving side (a band, no midpoint); tenders are matched reporting on that
 * topic; disruptions are rivals' own still-showing notices.
 */
export interface Opportunities {
  savings: ImpactChange[];
  savingLow: number;
  savingHigh: number;
  currency: string;
  canPrice: boolean;
  tenders: MarketEvent[];
  tendersTotal: number;
  disruptions: Disruption[];
  windowDays: number;
  windowChoices: number[];
}

export interface MarketTopic {
  topic: string;
  count: number;
  urgent: number;
}

export interface MarketHeadline {
  articleId: number;
  title: string;
  sourceName: string | null;
  publishedAt: string | null;
  topic: string | null;
  urgency: string | null;
}

export interface MarketCommodity {
  commodity: string;
  count: number;
  unit: string | null;
  latestValue: number | null;
  latestDate: string | null;
  /** First printed reading to latest; null below two readings. */
  change: number | null;
}

/**
 * One industry's market in the window: how much reporting reached the topics
 * it follows, the latest of it, and the printed figures for what it buys.
 * Counts and quotes only; nothing is scored or summarised by a model.
 */
export interface Market {
  slug: string;
  label: string;
  mine: boolean;
  articleCount: number;
  urgentCount: number;
  topics: MarketTopic[];
  latest: MarketHeadline[];
  commodities: MarketCommodity[];
}

export interface Markets {
  items: Market[];
  windowDays: number;
  windowChoices: number[];
  mine: string | null;
}

/** A printed figure with the article it came from. Never without one. */
export interface FactRow extends Fact {
  articleId: number;
  articleTitle: string | null;
  sourceName: string | null;
  publishedAt: string | null;
  url: string | null;
}

export interface FactReading {
  date: string;
  value: number;
  articleId: number;
  sourceName: string;
}

/**
 * One commodity across the window, as arithmetic over its printed readings.
 * `change` is null below two readings or off a zero base; `plottable` is
 * false below two dated readings, and the view must not draw a line then.
 */
export interface FactCommodity {
  commodity: string;
  count: number;
  unit: string | null;
  readings: FactReading[];
  latestValue: number | null;
  latestDate: string | null;
  change: number | null;
  plottable: boolean;
}

export interface Facts {
  items: FactRow[];
  total: number;
  offset: number;
  limit: number;
  commodity: string | null;
  windowDays: number;
  windowChoices: number[];
  commodities: FactCommodity[];
}

export interface IndicatorPoint {
  date: string;
  value: number;
}

export interface Indicator {
  commodity: string;
  label: string;
  unit: string | null;
  because: string | null;
  points: IndicatorPoint[];
  change: number | null;
  direction: string;
  /** False when there are fewer than two points. One figure is a dot, and
   *  drawing it as a flat line asserts a stability the data does not show. */
  plottable: boolean;
}

export interface SocialPost {
  id: number;
  url: string;
  title: string | null;
  body: string | null;
  publishedAt: string | null;
  /** Null where the platform does not expose it. Null is not zero. */
  viewCount: number | null;
  likeCount: number | null;
  commentCount: number | null;
}

export interface SocialProfile {
  id: number;
  platform: string;
  platformLabel: string;
  handle: string;
  url: string;
  /** Only `declared` is theirs: their own website links to it. */
  verification: string;
  /** The page of theirs that linked it. "How do you know?" always answers. */
  evidenceUrl: string | null;
  evidenceNote: string | null;
  verifiedAt: string | null;
  /**
   * Why nothing has been collected. Empty means collection is possible and
   * simply has not run — a different thing from forbidden, and the only
   * difference a reader can act on.
   */
  collectionLimitation: string;
  setupRequired: string;
  postCount: number;
}

export interface SocialFinding {
  id: number;
  kind: string;
  /**
   * `reported` | `assessed`. Neither means confirmed. A post is the company's
   * own and promotional, so `reported` means *they said this* — good evidence
   * an announcement was made, weak evidence that it was true. Rendering these
   * as established facts misreads the field.
   */
  verification: string;
  headline: string;
  /** The words from the post it was read from, checked before storing. */
  evidence: string | null;
  location: string | null;
  occurredOn: string | null;
  /** Always present: the row cannot exist without the post behind it. */
  postId: number;
  postUrl: string;
  platform: string;
  platformLabel: string;
}

/**
 * One engagement metric, with its own denominator attached.
 *
 * `counted` is how many posts carried this metric at all. A typical view
 * count drawn from two posts out of twenty is a different claim from one
 * drawn from all twenty, and a figure that does not say which invites the
 * reader to assume the second.
 */
export interface EngagementFigure {
  /** A median, not a mean. One video that travelled is not a typical reach. */
  typical: number;
  counted: number;
}

/**
 * What a competitor's audience did with what they posted.
 *
 * Arithmetic over stored metrics — no model is involved, and none should be:
 * the figures are already in the database and asking one to characterise a
 * trend it could not check would be inventing a finding.
 *
 * Every field is optional because every one can be genuinely unknown, and
 * null here never means zero. `limitation` says which kind of unknown it is.
 */
export interface SocialEngagement {
  postsCounted: number;
  windowDays: number | null;
  /** The typical gap between uploads. Once a week is a different competitor
   *  from once a quarter, and that is what "how active are they" means. */
  cadenceDays: number | null;

  views: EngagementFigure | null;
  likes: EngagementFigure | null;
  comments: EngagementFigure | null;

  /** "rising", "falling" or "steady". Null when there is not enough to say —
   *  a state to render, never a reason to default to "steady". */
  direction: string | null;
  /** The size of that move, as a fraction. Shown with the direction and
   *  never instead of it. */
  change: number | null;

  bestPostId: number | null;
  bestPostUrl: string | null;
  bestPostViews: number | null;

  limitation: string;
}

/**
 * A notice a watched company has put on its own website.
 *
 * `text` is their wording, never ours, and `url` is the page it was taken
 * from. `stillUp` is false once a pass has stopped finding it: a disruption
 * that ended is a different fact from one running today.
 */
export interface CompanyNotice {
  id: number;
  url: string;
  text: string;
  firstSeenAt: string;
  lastSeenAt: string;
  goneAt: string | null;
  stillUp: boolean;
}

export interface CompetitorSocial {
  companyId: number;
  profiles: SocialProfile[];
  posts: SocialPost[];
  findings: SocialFinding[];
  /** What their website says, still-showing first. */
  notices: CompanyNotice[];
  /** Why there are none: no website on file reads differently from quiet. */
  noticesLimitation: string;
  /** Null when nothing has been collected: the panel already has a sentence
   *  for that, and a shape full of nulls would only repeat it. */
  engagement: SocialEngagement | null;
  limitation: string;
  /**
   * Why there are no findings. Not collected, collected but not analysed, and
   * analysed with nothing to report are three different states, and only the
   * middle one is anybody's to act on. Empty when findings are present.
   */
  findingsLimitation: string;
}

export interface ImpactChange {
  articleId: number;
  title: string;
  url: string;
  publishedAt: string | null;
  topic: string | null;
  /**
   * The two ends of the band, sign dropped, smallest first. A saving is
   * stored as a negative band, so `isSaving` carries the direction — do not
   * infer it from these, which are always positive.
   */
  amountLow: number;
  amountHigh: number;
  pctLow: number | null;
  pctHigh: number | null;
  currency: string;
  isSaving: boolean;
  confidence: string | null;
  timeHorizon: string | null;
  effectChannel: string | null;
}

export interface ImpactMonth {
  month: string;
  low: number;
  high: number;
  changes: number;
}

export interface ImpactReason {
  reason: string;
  count: number;
}

/**
 * There is no expected case, deliberately. The band comes from coefficient
 * ranges and carries no distribution, so a midpoint would be a figure
 * nothing computed. Label which end is the better outcome instead.
 */
export interface ImpactLedger {
  currency: string;
  costLow: number;
  costHigh: number;
  savingLow: number;
  savingHigh: number;
  costs: ImpactChange[];
  savings: ImpactChange[];
  months: ImpactMonth[];
  unpricedReasons: ImpactReason[];
  unpricedCount: number;
  considered: number;
  pricedCount: number;
  canPrice: boolean;
}

export interface ImpactFact {
  commodity: string | null;
  direction: string | null;
  magnitude: number | null;
  unit: string | null;
  previousValue: number | null;
  newValue: number | null;
  evidence: string | null;
}

export interface ImpactCoefficient {
  key: string;
  low: number;
  high: number;
  edited: boolean;
}

/** How one figure was arrived at. Every part is a stored snapshot. */
export interface ImpactWorking {
  articleId: number;
  title: string | null;
  estimated: boolean;
  unestimableReason: string | null;
  amountLow: number | null;
  amountHigh: number | null;
  pctLow: number | null;
  pctHigh: number | null;
  currency: string;
  confidence: string | null;
  timeHorizon: string | null;
  effectChannel: string | null;
  explanation: string | null;
  assumptions: string[];
  actions: string[];
  facts: ImpactFact[];
  coefficients: ImpactCoefficient[];
  profileSnapshot: Record<string, unknown>;
  formulaVersion: string | null;
  computedAt: string | null;
}

export interface DailyCount {
  date: string;
  total: number;
  urgent: number;
  specific: number;
}

export interface OverviewStats {
  totalItems: number;
  urgentCount: number;
  specificCount: number;
  /** A fortnight of daily counts, oldest first, on the reader's clock. */
  daily?: DailyCount[];
  /** The week before this one, for the trend arrows. */
  previousTotal?: number;
  previousUrgent?: number;
  previousSpecific?: number;
  pricedCount: number;
  /** Summed across distinct changes, not articles. */
  exposurePctLow: number;
  exposurePctHigh: number;
  exposureAmountLow: number;
  exposureAmountHigh: number;
  /** ISO 4217, the business's own. What the two amounts above are counted in. */
  currency: string;
  canPrice: boolean;
}

export interface CompanyMention {
  id: number;
  name: string;
  mentions: number;
  latestHeadline: string | null;
  latestArticleId: number | null;
}

export interface Overview {
  stats: OverviewStats;
  risks: MarketEvent[];
  opportunities: MarketEvent[];
  recent: MarketEvent[];
  indicators: Indicator[];
  companies: CompanyMention[];
}

export interface Development {
  id: number;
  kind: string;
  /** `reported` is what an article said; `assessed` is our reading of it. */
  verification: "reported" | "assessed" | string;
  headline: string;
  evidence: string | null;
  location: string | null;
  occurredOn: string | null;
  amount: number | null;
  amountUnit: string | null;
  /** Never absent. A claim about a company cannot exist without its source. */
  articleId: number;
  articleTitle: string | null;
  sourceName: string | null;
  /**
   * Which watched company this is about. Present on the shared timeline so
   * the client can lay companies side by side; absent on the per-company
   * route, where it would only repeat the URL.
   */
  companyId?: number | null;
  companyName?: string | null;
}

export interface Competitor {
  id: number;
  name: string;
  relationship: string;
  /** `suggested` is a question, not a competitor. Render it as one. */
  status: "suggested" | "confirmed" | "rejected" | string;
  sector: string | null;
  website: string | null;
  headOffice: string | null;
  notes: string | null;
  suggestionNote: string | null;
  /** direct | indirect | emerging | substitute | unknown */
  competitorType: string;
  /**
   * "peer" — somebody they actually compete with — or "major", a market
   * leader shown for context. A different axis from `competitorType`, which
   * says *how* a company competes and not whether the reader is in the same
   * fight at all: a six-van courier and Pakistan Post are both logistics.
   * "unknown" for anything classified before this existed; render it as
   * neither rather than guessing.
   */
  scale: string;
  /**
   * `observed` means an article we hold named this company and
   * `evidenceArticleId` points at it. `verified` means a web search found
   * it and its own homepage, which we fetched, names it; `evidenceUrl` is
   * that page. `unverified` means the model produced the name and we have
   * no record of our own.
   *
   * The interface must show the difference. It is the brief's rule — Groq is
   * the analysis engine, not the source of truth — made visible to the person
   * deciding whether to watch a company.
   */
  evidenceLevel: "observed" | "verified" | "unverified" | string;
  evidenceArticleId: number | null;
  evidenceUrl: string | null;
  evidenceSnippet: string | null;
  /** 0–1 overlap score. Never a probability that the company exists. */
  confidence: number | null;
  location: string | null;
  mentions: number;
  developmentCount: number;
  latest: Development | null;
  /** unchecked | ok | moved | unreachable | name_missing: the weekly website check. */
  verificationStatus: string;
  lastVerifiedAt: string | null;
  lastMentionedAt: string | null;
  /**
   * What the page should say about this company, if anything: "website
   * unreachable for 3 weekly checks", "no news mention for 200 days".
   * Written on the server so every client says the same. A flag is a note;
   * the company stays watched until the reader decides otherwise.
   */
  flags: string[];
}

export interface Competitors {
  confirmed: Competitor[];
  suggested: Competitor[];
  developments: Development[];
  discoveryAvailable: boolean;

  /** The window these were read from, and what else may be asked for.
   *  Served so the control cannot offer a range the server would reject. */
  windowDays: number;
  windowChoices: number[];
  /** "newest" or "oldest". */
  sort: string;
  /**
   * Why the timeline is empty, when it is.
   *
   * Four states look identical from a blank panel — nothing watched, nothing
   * collected that names them, named but not yet read, read and nothing
   * happened — and only one of them is anybody's to act on. Empty when there
   * are developments to show.
   */
  developmentsLimitation: string;
}

export interface AskSource {
  index: number;
  articleId: number;
  title: string;
  sourceName: string | null;
  publishedAt: string | null;
}

export interface Answer {
  ok: boolean;
  answer: string;
  confident: boolean;
  sources: AskSource[];
  error: string;
}

export interface Ok {
  ok: boolean;
  message: string;
}

/* -- what a business depends on ------------------------------------------- */

/**
 * One thing a business buys or pays for.
 *
 * `observations` is how many points its chart would draw in the current
 * window, and it is often zero. That is a normal state: a builder who buys
 * bricks depends on bricks whether or not a newspaper has printed a brick
 * price this quarter. The row is shown either way — hiding it was the bug
 * that made a Lahore construction company look like it bought two things.
 */
export interface Dependency {
  slug: string;
  label: string;
  category: "material" | "operational" | string;
  unit: string | null;
  /** "industry" — our guess from their sector; "profile" — what they typed
   *  at sign-up; "user" — added afterwards. Shown so a guess reads as one. */
  source: "industry" | "profile" | "user" | string;
  enabled: boolean;
  observations: number;
  latestValue: number | null;
  change: number | null;
  direction: string;
}

export interface Dependencies {
  industry: string | null;
  industryLabel: string | null;
  rangeKey: string;
  ranges: string[];
  items: Dependency[];
  /** In the catalogue for their industry but not on their list. */
  available: Dependency[];
}

/** One price, read out of one article, on one day. */
export interface Observation {
  date: string;
  value: number;
  unit: string | null;
  articleId: number;
  sourceName: string;
  evidence: string | null;
  /** How many articles printed this same figure for this day. */
  corroborations: number;
}

/**
 * A dependency's price over time.
 *
 * `points` may be empty, and the view must render that as "no price data
 * collected yet" — never a flat line, never a placeholder series.
 * `searchedTerms` says what was looked for, which turns a dead end into
 * something a reader can judge.
 */
export interface DependencyHistory {
  slug: string;
  label: string;
  unit: string | null;
  category: string;
  rangeKey: string;
  ranges: string[];
  points: Observation[];
  searchedTerms: string[];
  latest: Observation | null;
  previous: Observation | null;
  /** Between the last two recorded prices, not across the window edges. */
  change: number | null;
  windowChange: number | null;
  direction: string;
  hasData: boolean;
  plottable: boolean;
}

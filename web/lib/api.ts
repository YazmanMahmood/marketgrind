/**
 * The one place this application talks to the backend.
 *
 * Every call goes through `request`, which exists so that three things are
 * true everywhere rather than in most places:
 *
 *   **Credentials travel.** `credentials: "same-origin"` sends the session
 *   cookie. It is HttpOnly, so nothing here can read it, and nothing here
 *   needs to.
 *
 *   **A 401 is a signed-out user, not an error to render.** The backend
 *   answers JSON 401 rather than redirecting, precisely so this layer can
 *   tell the difference; `ApiError.isUnauthorised` is how a caller decides
 *   between "send them to sign in" and "show what went wrong".
 *
 *   **Mutations carry the CSRF token.** Fetched once from `/api/v1/me` and
 *   cached for the session. A caller cannot forget it, because `post` adds
 *   it rather than asking.
 *
 * No API key, no bearer token and nothing sensitive is ever held here. The
 * Groq key lives in the Python process and never leaves it.
 */

import type {
  Answer,
  Brief,
  Competitor,
  Competitors,
  CompetitorSocial,
  Dependencies,
  Dependency,
  DependencyHistory,
  Development,
  Alerts,
  Companies,
  CompetitiveAnalysis,
  Facts,
  Feed,
  MarketAnalysis,
  Markets,
  Monitoring,
  Newsletters,
  Opportunities,
  ImpactLedger,
  ImpactWorking,
  KeywordsSaved,
  LatestPosts,
  MarketEvent,
  Me,
  Ok,
  Geo,
  IndustryOption,
  Overview,
  RebuiltIssue,
  SessionStarted,
  Settings,
  Sources,
  SearchResults,
  CalendarAnswer,
  PriceWatch,
  WhatIf,
  WeeklyBrief,
  Team,
  TelegramStatus,
  SavedSearch,
  Relevance,
  Regulations,
  Tenders,
  NoteData,
  Freshness,
  CityPrices,
  SharedItem,
  PushStatus,
} from "@/lib/types";

export class ApiError extends Error {
  readonly status: number;

  /**
   * Per-input messages, when the backend had one for each.
   *
   * Registration answers this way: a form that says "something was wrong"
   * sends the reader hunting, and the server already knows which field it
   * objected to. Keyed by the camelCase field name the request used.
   */
  readonly fields?: Record<string, string>;

  constructor(status: number, message: string, fields?: Record<string, string>) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.fields = fields;
  }

  /** The user is not signed in. Send them to sign in; do not show an error. */
  get isUnauthorised(): boolean {
    return this.status === 401;
  }

  /** Usually a stale CSRF token, which a reload fixes. */
  get isForbidden(): boolean {
    return this.status === 403;
  }

  get isNotFound(): boolean {
    return this.status === 404;
  }
}

/**
 * The CSRF token for this session.
 *
 * Cached because it does not change within a session and fetching it before
 * every mutation would double the request count for no benefit. Cleared on a
 * 403 so the next attempt re-reads it rather than failing forever.
 */
let csrfToken: string | null = null;
// The /me request in flight, so two mutations fired together share it
// rather than each asking who we are.
let csrfInFlight: Promise<string> | null = null;

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

async function ensureCsrfToken(): Promise<string> {
  if (csrfToken) return csrfToken;
  if (!csrfInFlight) {
    csrfInFlight = request<Me>("/api/v1/me")
      .then((me) => {
        csrfToken = me.csrfToken;
        return me.csrfToken;
      })
      .finally(() => {
        csrfInFlight = null;
      });
  }
  return csrfInFlight;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(path, {
    ...init,
    credentials: "same-origin",
    headers: {
      Accept: "application/json",
      ...(init.body ? { "Content-Type": "application/json" } : {}),
      ...init.headers,
    },
  });

  if (!response.ok) {
    if (response.status === 403 || response.status === 401) {
      // A 403 is most likely a token from a session that has since been
      // replaced; a 401 is a session that has ended. Either way the token
      // belongs to nobody now, and whoever signs in next must not send it.
      csrfToken = null;
    }
    let message = response.statusText;
    let fields: Record<string, string> | undefined;
    try {
      const detail = (await response.json())?.detail;
      if (typeof detail === "string") {
        message = detail;
      } else if (Array.isArray(detail)) {
        // FastAPI's own schema validation. A reader seeing one of these means
        // a bound the browser should have caught first, so the first entry is
        // enough to debug with and the rest would only be noise.
        if (typeof detail[0]?.msg === "string") message = detail[0].msg;
      } else if (detail && typeof detail === "object") {
        // Ours: a sentence for the form and one per field it objected to.
        if (typeof detail.message === "string") message = detail.message;
        if (detail.fields && typeof detail.fields === "object") {
          fields = detail.fields as Record<string, string>;
        }
      }
    } catch {
      // A non-JSON error body means something upstream of the API answered --
      // a proxy, or the Jinja app. The status is what matters.
    }
    throw new ApiError(response.status, message, fields);
  }

  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

async function post<T>(path: string, body?: unknown): Promise<T> {
  const token = await ensureCsrfToken();
  return request<T>(path, {
    method: "POST",
    headers: { "X-CSRF-Token": token },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

/** Query-string builder that omits empty values rather than sending `?q=`. */
function query(params: Record<string, string | number | boolean | undefined | null>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "" || value === false) continue;
    search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

export interface FactFilters extends Record<string, string | number | boolean | undefined | null> {
  commodity?: string;
  days?: number;
  offset?: number;
  limit?: number;
}

export interface FeedFilters extends Record<string, string | number | boolean | undefined | null> {
  topic?: string;
  urgency?: string;
  unread?: boolean;
  saved?: boolean;
  q?: string;
  offset?: number;
  limit?: number;
}

export const api = {
  me: () => request<Me>("/api/v1/me"),

  /**
   * Sign in.
   *
   * Sent through `request` rather than `post`, and the difference matters:
   * `post` fetches a CSRF token first, and fetching one means calling `/me`,
   * which answers 401 to exactly the person trying to sign in. There is no
   * session yet to hold a token, which is why the route does not ask for one.
   *
   * The token for the session this just started comes back in the response,
   * so the first mutation afterwards does not need a round trip to find it.
   * `next` is a request, not a decision — the server picks where to land.
   */
  signIn: async (email: string, password: string, next?: string) => {
    const started = await request<SessionStarted>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password, next }),
    });
    setCsrfToken(started.csrfToken);
    return started;
  },

  /** Create an account and sign into it. Field errors arrive on
   *  `ApiError.fields`; everything else is one sentence. */
  register: async (payload: {
    email: string;
    password: string;
    /** Asked by onboarding, not by the form. Accepted here so a caller that
     *  already knows it does not have to make a second request. */
    fullName?: string;
    companyName?: string;
    phone?: string;
  }) => {
    const started = await request<SessionStarted>("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    setCsrfToken(started.csrfToken);
    return started;
  },

  /**
   * Sign out, and delete the session row behind the cookie.
   *
   * CSRF-protected, so this one goes through `post`. The cached token is
   * dropped afterwards because it belonged to a session that no longer
   * exists, and reusing it would fail every mutation until a reload.
   */
  signOut: async () => {
    const result = await post<Ok>("/api/v1/auth/logout");
    setCsrfToken(null);
    return result;
  },

  overview: () => request<Overview>("/api/v1/overview"),

  feed: (filters: FeedFilters = {}) => request<Feed>(`/api/v1/feed${query(filters)}`),

  /** The reader is here; returns where "new since your last visit" is drawn. */
  recordVisit: () => post<{ since: string | null }>("/api/v1/visits"),

  /** The what-if choices, or a priced hypothetical when one is asked. */
  whatIf: (ask?: { scenario: string; change: number; commodity?: string }) =>
    request<WhatIf>(`/api/v1/what-if${ask ? query(ask) : ""}`),
  setFeedback: (id: number, verdict: "useful" | "not_relevant" | null) =>
    post<{ verdict: string | null }>(`/api/v1/events/${id}/feedback`, { verdict }),
  relevance: () => request<Relevance>("/api/v1/relevance"),
  freshness: () => request<Freshness>("/api/v1/freshness"),
  cityPrices: (item?: string) =>
    request<CityPrices>(`/api/v1/city-prices${item ? `?item=${encodeURIComponent(item)}` : ""}`),
  saveItemNote: (id: number, note: string, tags: string[]) => post<NoteData>(`/api/v1/events/${id}/note`, { note, tags }),
  companyNote: (id: number) => request<NoteData>(`/api/v1/competitors/${id}/note`),
  saveCompanyNote: (id: number, note: string, tags: string[]) =>
    post<NoteData>(`/api/v1/competitors/${id}/note`, { note, tags }),
  teamPeople: () => request<Array<{ id: number; email: string; name: string | null }>>("/api/v1/team/people"),
  share: (payload: { toId: number; articleId?: number; companyId?: number; comment: string }) =>
    post<Ok>("/api/v1/shares", payload),
  sharedWithMe: () => request<SharedItem[]>("/api/v1/shares"),
  markShareRead: (id: number) => post<Ok>(`/api/v1/shares/${id}/read`),
  tenders: () => request<Tenders>("/api/v1/tenders"),
  tenderRemind: (id: number) => post<Ok>(`/api/v1/tenders/${id}/remind`),
  regulations: (upcoming = false) => request<Regulations>(`/api/v1/regulations${upcoming ? "?upcoming=true" : ""}`),
  mute: (kind: "topic" | "source" | "company", value: string, label: string) =>
    post<Relevance>("/api/v1/mutes", { kind, value, label }),
  undoMute: (id: number) => post<Relevance>(`/api/v1/mutes/${id}/undo`),
  resetRule: (reason: string) => post<Relevance>(`/api/v1/rules/${encodeURIComponent(reason)}/reset`),
  savedSearches: () => request<SavedSearch[]>("/api/v1/saved-searches"),
  saveSearch: (payload: { name: string; query?: string | null; filters: Record<string, string> }) =>
    post<SavedSearch>("/api/v1/saved-searches", payload),
  deleteSavedSearch: (id: number) => post<Ok>(`/api/v1/saved-searches/${id}/delete`),
  watchTerm: (term: string) => post<{ terms: string[]; matched: number; message: string }>("/api/v1/monitoring/keywords/add", { term }),
  push: () => request<PushStatus>("/api/v1/push"),
  pushSubscribe: (subscription: { endpoint: string; p256dh: string; auth: string }) =>
    post<PushStatus>("/api/v1/push/subscribe", subscription),
  pushUnsubscribe: (endpoint: string) => post<PushStatus>("/api/v1/push/unsubscribe", { endpoint }),
  telegram: () => request<TelegramStatus>("/api/v1/telegram"),
  connectTelegram: () => post<TelegramStatus>("/api/v1/telegram/connect"),
  disconnectTelegram: () => post<TelegramStatus>("/api/v1/telegram/disconnect"),
  team: () => request<Team>("/api/v1/team"),
  inviteMember: (email: string) =>
    post<{ id: number; email: string; expiresAt: string; path: string }>("/api/v1/team/invites", { email }),
  joinTeam: (token: string) => post<Ok>(`/api/v1/team/join/${encodeURIComponent(token)}`),
  removeMember: (id: number) => post<Ok>(`/api/v1/team/members/${id}/remove`),
  leaveTeam: () => post<Ok>("/api/v1/team/leave"),
  weeklyBrief: () => request<WeeklyBrief>("/api/v1/brief/weekly"),
  shareWeeklyBrief: () => post<{ path: string; expiresAt: string }>("/api/v1/brief/weekly/share"),
  stopSharingWeeklyBrief: () => post<Ok>("/api/v1/brief/weekly/share/stop"),
  sharedBrief: (token: string) => request<WeeklyBrief>(`/api/v1/brief/shared/${encodeURIComponent(token)}`),
  priceWatches: () => request<PriceWatch[]>("/api/v1/price-watches"),
  addPriceWatch: (payload: { commodity: string; direction: "above" | "below"; threshold: number; unit?: string | null }) =>
    post<PriceWatch>("/api/v1/price-watches", payload),
  rearmPriceWatch: (id: number) => post<PriceWatch>(`/api/v1/price-watches/${id}/rearm`),
  deletePriceWatch: (id: number) => post<Ok>(`/api/v1/price-watches/${id}/delete`),

  /** Scheduled events in the reader's markets, from official calendars only. */
  calendar: (days = 14) => request<CalendarAnswer>(`/api/v1/calendar?days=${days}`),

  /** The command palette's lookup: the reader's own companies, prices and feed items. */
  search: (q: string) => request<SearchResults>(`/api/v1/search?q=${encodeURIComponent(q)}`),

  facts: (filters: FactFilters = {}) => request<Facts>(`/api/v1/facts${query(filters)}`),

  competitiveAnalysis: (filters: { days?: number } = {}) =>
    request<CompetitiveAnalysis>(`/api/v1/analysis/competitive${query(filters)}`),

  writeCompetitiveAnalysis: (days: number) =>
    post<CompetitiveAnalysis>("/api/v1/analysis/competitive", { days }),

  alerts: (filters: { limit?: number } = {}) =>
    request<Alerts>(`/api/v1/alerts${query(filters)}`),

  newsletters: (filters: { limit?: number } = {}) =>
    request<Newsletters>(`/api/v1/newsletters${query(filters)}`),

  newsletterIssue: (id: number) => request<RebuiltIssue>(`/api/v1/newsletters/${id}`),

  sources: (filters: { q?: string; days?: number } = {}) =>
    request<Sources>(`/api/v1/sources${query(filters)}`),

  monitoring: (filters: { days?: number } = {}) =>
    request<Monitoring>(`/api/v1/monitoring${query(filters)}`),

  saveKeywords: (keywords: string) =>
    post<KeywordsSaved>("/api/v1/monitoring/keywords", { keywords }),

  marketAnalysis: (filters: { days?: number } = {}) =>
    request<MarketAnalysis>(`/api/v1/analysis/market${query(filters)}`),

  writeMarketAnalysis: (days: number) =>
    post<MarketAnalysis>("/api/v1/analysis/market", { days }),

  opportunities: (filters: { days?: number } = {}) =>
    request<Opportunities>(`/api/v1/opportunities${query(filters)}`),

  markets: (filters: { days?: number } = {}) =>
    request<Markets>(`/api/v1/markets${query(filters)}`),

  companies: (filters: { days?: number; q?: string; scope?: string } = {}) =>
    request<Companies>(`/api/v1/companies${query(filters)}`),

  watchCompany: (name: string, relationship: string) =>
    post<Competitor>("/api/v1/companies/watch", { name, relationship }),
  watchFromUrl: (url: string, relationship: string) =>
    post<Competitor>("/api/v1/companies/from-url", { url, relationship }),
  importCompanies: (csv: string) =>
    post<{ added: string[]; updated: string[]; skipped: Array<{ line: number; reason: string }> }>(
      "/api/v1/companies/import",
      { csv }
    ),

  event: (id: number) => request<MarketEvent>(`/api/v1/events/${id}`),

  toggleSave: (id: number) => post<Ok>(`/api/v1/events/${id}/save`),

  /** Who is watched and what they have been reported doing. `days` is
   *  clamped server-side to the offered choices. */
  competitors: (days?: number, sort?: string) =>
    request<Competitors>(`/api/v1/competitors${query({ days, sort })}`),

  competitor: (id: number) => request<Competitor>(`/api/v1/competitors/${id}`),

  competitorDevelopments: (id: number) =>
    request<Development[]>(`/api/v1/competitors/${id}/developments`),

  /**
   * A competitor's verified social accounts and anything collected from
   * them. Read-only: discovery and collection touch the network and live
   * behind a command, not a page load.
   */
  competitorSocial: (id: number) =>
    request<CompetitorSocial>(`/api/v1/competitors/${id}/social`),

  /**
   * One live Google search, through Gemini, for a competitor's latest
   * public posts. Shown to this reader and stored nowhere, which is why it
   * is a POST behind a button and not a query the page runs on load.
   */
  checkLatestPosts: (id: number) =>
    post<LatestPosts>(`/api/v1/competitors/${id}/posts/check`),

  /** Answer a suggestion. Until this runs the name counts for nothing. */
  decideCompetitor: (id: number, confirm: boolean) =>
    post<Ok>(`/api/v1/competitors/${id}/decide?confirm=${confirm}`),

  /** Take back a dismissal from its Undo toast. */
  undoDismissCompetitor: (id: number) => post<Ok>(`/api/v1/competitors/${id}/undo-dismiss`),

  suggestCompetitors: () => post<Ok>("/api/v1/competitors/suggest"),

  /** The website for a watched company, given by hand. Empty clears it;
   *  the weekly check then verifies the page names the company. */
  setCompetitorWebsite: (id: number, website: string | null) =>
    post<Ok>(`/api/v1/competitors/${id}/website`, { website }),

  /** Every industry and what it buys, so onboarding can offer a list to
   *  tick instead of a box to fill. */
  industries: () => request<IndustryOption[]>("/api/v1/industries"),
  geo: () => request<Geo>("/api/v1/geo"),

  /** Save the progressive onboarding form. Validated again server-side. */
  saveOnboarding: (payload: Record<string, unknown>) =>
    post<Ok>("/api/v1/onboarding", payload),

  /**
   * Everything the settings page shows, in one request.
   *
   * One read and seven writes, deliberately asymmetric. The page renders as
   * a whole, so reading it in pieces would paint it in pieces; the forms are
   * saved one at a time, so a single write payload would let a client clear
   * a field it never rendered.
   */
  settings: () => request<Settings>("/api/v1/settings"),

  saveEmailSettings: (payload: {
    digestEnabled: boolean;
    immediateAlertsEnabled: boolean;
    digestHour: number;
    timezone?: string;
    digestFrequency?: "daily" | "weekly";
    digestWeekday?: number;
    digestSections?: string[];
    setQuiet?: boolean;
    quietStart?: number | null;
    quietEnd?: number | null;
  }) => post<Ok>("/api/v1/settings/email", payload),

  /** Replace, rather than merge. Unticking a box has to mean something. */
  saveInterests: (payload: { topics: string[]; cities: string[] }) =>
    post<Ok>("/api/v1/settings/interests", payload),

  saveBusinessSettings: (payload: Record<string, unknown>) =>
    post<Ok>("/api/v1/settings/business", payload),

  saveCostProfile: (payload: Record<string, unknown>) =>
    post<Ok>("/api/v1/settings/costs", payload),

  /** 403 means the current password was wrong, 422 that the new one is too
   *  short. Both are shown as they come back. */
  changePassword: (currentPassword: string, newPassword: string) =>
    post<Ok>("/api/v1/settings/password", { currentPassword, newPassword }),

  endOtherSessions: () => post<Ok>("/api/v1/settings/sessions/end-others"),

  /**
   * Delete the account and everything made from it. The password goes
   * with it so a page left open is not enough. The cached token is dropped
   * afterwards for the same reason as sign-out: the session it belonged to
   * has gone with the account.
   */
  deleteAccount: async (password: string) => {
    const result = await post<Ok>("/api/v1/settings/account/delete", { password });
    setCsrfToken(null);
    return result;
  },

  /** Ask for a reading of this business. It arrives as a draft to review. */
  generateBrief: () => post<Brief>("/api/v1/settings/brief"),

  /** Take exactly the boxes they ticked. This is the only path by which
   *  anything a model said reaches what the business is sent. */
  acceptBrief: (payload: { keywords: string[]; commodities: string[] }) =>
    post<Ok>("/api/v1/settings/brief/accept", payload),

  /** Everything they depend on, with or without a price behind it. */
  dependencies: (range?: string) =>
    request<Dependencies>(`/api/v1/dependencies${query({ range })}`),

  /** One dependency's price history. An empty series is a 200, not a 404. */
  dependencyHistory: (slug: string, range?: string) =>
    request<DependencyHistory>(`/api/v1/dependencies/${slug}${query({ range })}`),

  /** Keep or dismiss one. Dismissed rows are disabled, never deleted, so
   *  adding it back restores what we knew rather than starting again. */
  toggleDependency: (slug: string, enabled: boolean) =>
    post<Ok>(`/api/v1/dependencies/${slug}`, { enabled }),

  /** Add something our industry table did not think of. Matched against the
   *  catalogue first, so "sariya" revives the steel entry. */
  addDependency: (label: string) => post<Dependency>("/api/v1/dependencies", { label }),

  /**
   * What the window did to their costs. Reads stored estimates and totals
   * them; it computes nothing, so it is safe on a page load.
   */
  impact: (days?: number) => request<ImpactLedger>(`/api/v1/impact${query({ days })}`),

  /**
   * Where one figure came from — the facts, the dials and the profile, all
   * as they stood when it was computed. 404 when this user has no estimate
   * for the article, including when it is somebody else's.
   */
  impactWorking: (articleId: number) =>
    request<ImpactWorking>(`/api/v1/impact/${articleId}/working`),

  ask: (question: string) => post<Answer>("/api/v1/ask", { question }),

  askSuggestions: () => request<string[]>("/api/v1/ask/suggestions"),
};

"""The shapes the API returns.

Pydantic models rather than loose dicts, for one reason that matters: these
are the contract the TypeScript client is generated against, and a field that
quietly changes type is a bug that surfaces in the browser rather than here.

Three conventions run through all of them.

**Impact is a percentage.** The brief asks for percentage-based estimates
rather than absolute ones, and the estimator already stores both. `pct_low`
and `pct_high` are fractions of monthly cost -- 0.0123 is 1.23% -- and the
money figures are carried alongside as `amount_low` / `amount_high`, clearly
named so the two cannot be confused.

**A money figure never travels without its currency.** `amount_low` and
`amount_high` mean nothing on their own, so every shape carrying them
carries a `currency` beside them. These fields were `pkr_low` and `pkr_high`
until the market a business is in became a value rather than an assumption:
naming a currency in the field name meant the contract itself would have had
to break on the day a second market opened.

**A range is two numbers, never one.** No endpoint returns a midpoint. The
width is the honest uncertainty and collapsing it would be a claim this
product cannot support.

**Evidence travels with claims.** Anything asserting that something happened
carries its source: an article id, a publication name, and the sentence it was
read from where there is one.
"""

from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, Field

from app.countries import DEFAULT_COUNTRY, DEFAULT_CURRENCY


class Camel(BaseModel):
    """Base for everything the browser sees.

    Field names are snake_case in Python and camelCase on the wire, because
    the TypeScript side should read like TypeScript. `populate_by_name` keeps
    the Python names usable when constructing these server-side.
    """

    model_config = {
        "populate_by_name": True,
        "alias_generator": lambda name: "".join(
            part if index == 0 else part.capitalize()
            for index, part in enumerate(name.split("_"))
        ),
    }


# -- identity ----------------------------------------------------------------


class BusinessOut(Camel):
    industry: str | None = None
    industry_label: str | None = None
    business_type: str | None = None
    #: ISO 3166-1 alpha-2 and ISO 4217. Here so the client can format money
    #: and dates for the right market without a second request, and so a
    #: business in a market we have not launched can be told so rather than
    #: shown an empty feed with no explanation.
    country: str = DEFAULT_COUNTRY
    country_name: str | None = None
    currency: str = DEFAULT_CURRENCY
    currency_symbol: str | None = None
    #: How this market writes numbers and dates: a BCP 47 tag for
    #: `Intl.NumberFormat`, and "dmy" or "mdy". From app/countries.py.
    locale: str = "en"
    date_order: str = "dmy"
    #: The IANA zone this business keeps its hours in.
    timezone: str | None = None
    #: Every market this business follows, its own first.
    markets: list[str] = Field(default_factory=list)
    primary_city: str | None = None
    description: str | None = None
    #: What this business is exposed to, from the industry table plus their
    #: own answers. Drives which charts the overview is allowed to show.
    commodities: list[str] = Field(default_factory=list)
    has_cost_profile: bool = False
    onboarded: bool = False


class MeOut(Camel):
    """Who is asking, and the token they need to change anything.

    `csrf_token` is the existing session token, returned here so the client
    can put it in an `X-CSRF-Token` header. Reusing the mechanism the forms
    already use means there is one thing to reason about rather than two.
    """

    id: int
    email: str
    full_name: str
    company_name: str | None = None
    is_admin: bool = False
    csrf_token: str = ""
    business: BusinessOut | None = None
    #: Where "New since your last visit" draws its line; null on a first visit.
    last_visit_at: dt.datetime | None = None
    #: "owner" when others read this business, "member" when this person reads
    #: someone else's, null for a reader on their own.
    team_role: str | None = None


# -- authentication ----------------------------------------------------------


class VisitOut(Camel):
    """What `POST /visits` answers: the line "new" is drawn at."""

    since: dt.datetime | None = None


class SignInIn(Camel):
    """What the sign-in form sends.

    `next` is where the browser was heading before it was asked to sign in.
    It is a path this application serves, and it is checked against
    `safe_next` rather than trusted -- see the route.
    """

    #: Only an upper bound, deliberately. A length rule here would answer a
    #: short password with 422 and a wrong one with 401, and the difference
    #: is readable from outside: it says the stored password is longer than
    #: what was tried. Everything that is not a correct pair gets 401.
    email: str = Field(max_length=320)
    #: Bounded, because the password goes straight into scrypt and scrypt is
    #: deliberately expensive. Without a cap, a megabyte of "password" is a
    #: cheap request that buys an expensive hash.
    password: str = Field(max_length=1024)
    next: str | None = Field(default=None, max_length=500)


class RegisterIn(Camel):
    """What the registration form sends.

    Two required answers: an address to reach them at and a password. That is
    the whole form now.

    The name used to be asked here and is not, because registration is the
    worst moment to ask anything: the reader has no account yet, nothing has
    been shown to them, and every field is one more reason to close the tab.
    Onboarding asks for it on the next screen, beside the company name, where
    it costs nothing and has context. Until then `full_name` is empty, which
    the email templates already handle -- they greet without a name rather
    than greeting a blank.

    `companyName` is accepted but unused by the form today; onboarding owns
    it. It stays because the shape is cheap to keep and the field is real.
    """

    #: Upper bounds only. The lower bounds are checked in the route, which
    #: answers with a message per field -- "That does not look like an email
    #: address." rather than "String should have at least 1 character". A
    #: form that reports itself in schema vocabulary is a form people re-read.
    email: str = Field(max_length=320)
    password: str = Field(max_length=1024)
    full_name: str | None = Field(default=None, max_length=160)
    company_name: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=40)


class SessionOut(Camel):
    """The answer to a successful sign-in or registration.

    Two things the client cannot work out for itself:

    `csrf_token` saves it a round trip to `/me` before its first mutation.
    It is the token for the session that this very response just started, so
    fetching it separately would be a second request for something we are
    already holding.

    `next` is decided here rather than in the browser, because only the
    server knows whether this account has finished onboarding -- and because
    where a redirect may point is a security question, not a routing
    preference. The client navigates to it; it does not choose it.
    """

    ok: bool = True
    csrf_token: str
    next: str


# -- intelligence ------------------------------------------------------------


class SourceOut(Camel):
    id: int | None = None
    name: str
    #: "Why this source": its tier in words, its country, and when we last
    #: read it successfully.
    tier: str | None = None
    tier_label: str | None = None
    country: str | None = None
    last_success_at: dt.datetime | None = None
    domain: str | None = None
    credibility: int | None = None


class FactOut(Camel):
    """A figure read out of an article and checked against its text."""

    id: int
    commodity: str | None = None
    direction: str | None = None
    magnitude: float | None = None
    unit: str | None = None
    previous_value: float | None = None
    new_value: float | None = None
    effective_date: dt.date | None = None
    #: The sentence it was read from. The reader's proof that we read the
    #: number rather than produced it.
    evidence: str | None = None


class FactRowOut(FactOut):
    """A figure with the article it was printed in.

    `article_id` is required for the same reason a development's is: a
    number with no page behind it is a number we produced, and this ledger
    exists to show the ones we did not.
    """

    article_id: int
    article_title: str | None = None
    source_name: str | None = None
    published_at: dt.datetime | None = None
    url: str | None = None


class FactReadingOut(Camel):
    """One point on a commodity's line: a printed figure on a day."""

    date: dt.date
    value: float
    article_id: int
    source_name: str = ""


class FactCommodityOut(Camel):
    """One commodity across the window, as arithmetic over its readings."""

    commodity: str
    count: int
    unit: str | None = None
    readings: list[FactReadingOut] = Field(default_factory=list)
    latest_value: float | None = None
    latest_date: dt.date | None = None
    #: First reading to latest, as a fraction. None below two readings or
    #: off a zero base -- never 0, which would claim a stability nobody
    #: measured.
    change: float | None = None
    #: Two or more dated readings. One figure is a dot, not a line.
    plottable: bool = False


class FactsOut(Camel):
    items: list[FactRowOut] = Field(default_factory=list)
    total: int = 0
    offset: int = 0
    limit: int = 50
    commodity: str | None = None
    window_days: int = 90
    window_choices: list[int] = Field(default_factory=list)
    commodities: list[FactCommodityOut] = Field(default_factory=list)


class CompanyEntryOut(Camel):
    """A company the reporting named, grouped across articles.

    Nothing inferred: a count, two dates, the latest article, and whether
    this reader already watches it. Sector, size and relationship are the
    reader's to say.
    """

    key: str
    name: str
    mentions: int
    first_seen: dt.datetime | None = None
    last_seen: dt.datetime | None = None
    latest_article_id: int | None = None
    latest_title: str | None = None
    latest_source: str | None = None
    tracked_id: int | None = None
    relationship: str | None = None


class CompaniesOut(Camel):
    items: list[CompanyEntryOut] = Field(default_factory=list)
    #: "mine": named in reporting that matched this reader or is about
    #: their sector. "all": everyone the press named.
    scope: str = "mine"
    window_days: int = 90
    window_choices: list[int] = Field(default_factory=list)
    q: str | None = None


class WatchCompanyIn(Camel):
    name: str = Field(min_length=1, max_length=200)
    #: competitor | customer | supplier | other -- CompanyRelationship.
    relationship: str = "competitor"


class CompanyWebsiteIn(Camel):
    """The website a person gives for a company they watch. Empty clears it."""

    website: str | None = Field(default=None, max_length=300)


class EvidenceItemOut(Camel):
    """One numbered piece of evidence the brief may cite."""

    index: int
    company_id: int
    company: str
    source: str
    kind: str
    headline: str
    evidence: str | None = None
    occurred_on: dt.date | None = None
    url: str
    verification: str


class CompetitorRowOut(Camel):
    company_id: int
    name: str
    relationship: str
    scale: str
    mentions: int = 0
    developments: int = 0
    findings: int = 0
    notices: int = 0
    kinds: dict[str, int] = Field(default_factory=dict)
    latest: dt.date | None = None


class MoveOut(Camel):
    text: str
    #: Evidence numbers. Never empty: an uncited move was demoted to a gap.
    refs: list[int]


class CompanyBriefOut(Camel):
    company_id: int | None = None
    name: str
    summary: str
    moves: list[MoveOut] = Field(default_factory=list)
    #: low | medium | high, only with at least one cited move behind it.
    pressure: str | None = None
    why: str = ""


class CompetitiveAnalysisOut(Camel):
    """The watchlist as a whole: matrix, evidence, and a cited brief.

    `written` is false until a reader asks for the brief; the matrix and
    the evidence are always served. There is no score, ranking or market
    share here, and a test keeps it so.
    """

    window_days: int
    window_choices: list[int] = Field(default_factory=list)
    rows: list[CompetitorRowOut] = Field(default_factory=list)
    items: list[EvidenceItemOut] = Field(default_factory=list)
    briefs: list[CompanyBriefOut] = Field(default_factory=list)
    overall: str = ""
    gaps: list[str] = Field(default_factory=list)
    written: bool = False
    model_available: bool = False
    limitation: str = ""


class CompetitiveAnalysisIn(Camel):
    days: int | None = None


class MarketEvidenceOut(Camel):
    index: int
    article_id: int
    title: str
    source_name: str | None = None
    published_at: dt.datetime | None = None
    topic: str | None = None
    urgency: str | None = None
    summary: str | None = None
    why: str = ""
    figures: list[str] = Field(default_factory=list)
    band: str | None = None


class CitedOut(Camel):
    title: str = ""
    text: str
    #: Evidence numbers. Never empty: an uncited claim was demoted to a gap.
    refs: list[int]


class MarketAnalysisOut(Camel):
    """A reader's window as a whole, and a brief that cites it by number.

    No forecast, score or index field exists, and a test keeps it so.
    """

    window_days: int
    window_choices: list[int] = Field(default_factory=list)
    items: list[MarketEvidenceOut] = Field(default_factory=list)
    themes: list[CitedOut] = Field(default_factory=list)
    effects: list[CitedOut] = Field(default_factory=list)
    watch: list[CitedOut] = Field(default_factory=list)
    overall: str = ""
    gaps: list[str] = Field(default_factory=list)
    written: bool = False
    model_available: bool = False
    limitation: str = ""


class DisruptionOut(Camel):
    """A watched company's own notice that its service is interrupted."""

    company_id: int
    company_name: str
    notice: CompanyNoticeOut


class OpportunitiesOut(Camel):
    """What is working in the reader's favour, from three existing sources.

    Savings are the impact ledger's saving side -- a band per change, no
    midpoint, never netted against costs. Tenders are matched reporting on
    that topic. Disruptions are rivals' own still-showing notices.
    """

    savings: list[ImpactChangeOut] = Field(default_factory=list)
    saving_low: float = 0.0
    saving_high: float = 0.0
    currency: str = "PKR"
    can_price: bool = False
    tenders: list[EventOut] = Field(default_factory=list)
    tenders_total: int = 0
    disruptions: list[DisruptionOut] = Field(default_factory=list)
    window_days: int = 90
    window_choices: list[int] = Field(default_factory=list)


class AlertItemOut(Camel):
    article_id: int
    title: str


class AlertOut(Camel):
    """One email the product sent: what, when, whether it went."""

    id: int
    kind: str
    subject: str | None = None
    item_count: int = 0
    status: str
    sent_at: dt.datetime | None = None
    items: list[AlertItemOut] = Field(default_factory=list)


class AlertsOut(Camel):
    items: list[AlertOut] = Field(default_factory=list)
    total: int = 0
    email_enabled: bool = True
    digest_hour: int | None = None


class NewsletterScheduleOut(Camel):
    """When the next digest goes, on the reader's own clock, or why it
    will not."""

    enabled: bool
    hour: int
    next_at: dt.datetime | None = None
    suppressed: bool = False
    suppressed_reason: str | None = None
    #: The zone the hour is read in, and how to name it: "Asia/Karachi (PKT)".
    timezone: str = ""
    timezone_label: str = ""


class NextIssueOut(Camel):
    """The digest as it would go now: the same composition the sender uses,
    rendered by the same templates. Counts, not estimates."""

    subject: str
    item_count: int
    urgent_count: int
    finding_count: int
    html: str
    window_days: int


class IssueOut(Camel):
    """One newsletter that went (or failed to): the row the sender wrote."""

    id: int
    subject: str | None = None
    status: str
    sent_at: dt.datetime | None = None
    item_count: int = 0


class NewslettersOut(Camel):
    schedule: NewsletterScheduleOut
    next: NextIssueOut | None = None
    issues: list[IssueOut] = Field(default_factory=list)
    total: int = 0


class SourceEntryOut(Camel):
    """One publication the product reads, in a reader's terms: its state in
    one word, what it published in the window, and how much of that
    reached this reader. No credibility figure: that number is ours, not
    measured, and beside real counts it would read as one."""

    id: int
    name: str
    domain: str
    tier: str
    category: str
    language: str
    method: str
    state: str
    last_new_item_at: dt.datetime | None = None
    published: int = 0
    reached: int = 0
    latest_article_id: int | None = None
    latest_title: str | None = None
    latest_published_at: dt.datetime | None = None


class SourcesSummaryOut(Camel):
    total: int = 0
    collecting: int = 0
    quiet: int = 0
    reached_from: int = 0


class SourcesOut(Camel):
    items: list[SourceEntryOut] = Field(default_factory=list)
    summary: SourcesSummaryOut
    window_days: int
    window_choices: list[int] = Field(default_factory=list)
    silent_after_days: int


class RuleHitOut(Camel):
    value: str
    count: int


class MonitoringRuleOut(Camel):
    """One of the matcher's six rules: what it is watching for this reader
    right now, how often it fired in the window, and which values fired
    most. `edit_at` is where its inputs are changed; null means here."""

    reason: str
    terms: list[str] = Field(default_factory=list)
    default_terms: list[str] = Field(default_factory=list)
    matched: int = 0
    top: list[RuleHitOut] = Field(default_factory=list)
    edit_at: str | None = None


class MonitoringOut(Camel):
    rules: list[MonitoringRuleOut] = Field(default_factory=list)
    total: int = 0
    window_days: int
    window_choices: list[int] = Field(default_factory=list)
    keywords_text: str = ""
    industry_label: str = ""


class NoteIn(Camel):
    note: str | None = Field(default=None, max_length=2000)
    tags: list[str] = Field(default_factory=list, max_length=20)


class NoteOut(Camel):
    note: str | None = None
    tags: list[str] = Field(default_factory=list)


class PersonOut(Camel):
    id: int
    email: str
    name: str | None = None


class ShareIn(Camel):
    to_id: int
    article_id: int | None = None
    company_id: int | None = None
    comment: str | None = Field(default=None, max_length=500)


class ShareOut(Camel):
    id: int
    from_email: str
    title: str
    href: str
    comment: str | None = None
    created_at: dt.datetime
    read: bool = False


class CompanyFromUrlIn(Camel):
    url: str = Field(min_length=3, max_length=500)
    relationship: str = "competitor"


class CompanyImportIn(Camel):
    #: The CSV file's text, read in the browser. At most 200 rows are used.
    csv: str = Field(max_length=200_000)


class CompanyImportOut(Camel):
    added: list[str] = Field(default_factory=list)
    updated: list[str] = Field(default_factory=list)
    skipped: list[dict] = Field(default_factory=list)


class CityPriceOut(Camel):
    city: str
    low: float
    average: float
    high: float


class CityPricesOut(Camel):
    """One item across cities on PBS's newest collection day."""

    collected_on: dt.date | None = None
    items: list[str] = Field(default_factory=list)
    item: str | None = None
    unit: str | None = None
    currency: str = "PKR"
    rows: list[CityPriceOut] = Field(default_factory=list)
    #: The reader's own city when PBS reports it, to highlight.
    your_city: str | None = None
    source_name: str
    release_url: str | None = None
    file_url: str | None = None
    #: Set when the reader's markets have no source of this kind.
    note: str | None = None


class FreshnessOut(Camel):
    """When each kind of data last changed, so a page can say "Updated 2 hours ago"."""

    #: The newest successful read of any source in the reader's markets.
    sources_checked_at: dt.datetime | None = None
    #: The newest item that reached this business.
    feed_updated_at: dt.datetime | None = None
    #: The newest figure read from an article in the reader's markets.
    prices_updated_at: dt.datetime | None = None


class FeedbackIn(Camel):
    verdict: str | None = None


class MuteIn(Camel):
    kind: str = Field(max_length=20)
    value: str = Field(min_length=1, max_length=200)
    label: str = Field(default="", max_length=200)


class MuteOut(Camel):
    id: int
    kind: str
    label: str
    created_at: dt.datetime


class RuleWeightOut(Camel):
    reason: str
    label: str
    useful: int
    not_relevant: int
    weight: float
    turned_down: bool


class RelevanceOut(Camel):
    mutes: list[MuteOut] = Field(default_factory=list)
    rules: list[RuleWeightOut] = Field(default_factory=list)
    min_votes: int
    turn_down_below: float


class SavedSearchOut(Camel):
    id: int
    name: str
    query: str | None = None
    #: The feed's own URL parameters: topic, urgency, unread, saved.
    filters: dict = Field(default_factory=dict)


class SavedSearchIn(Camel):
    name: str = Field(min_length=1, max_length=120)
    query: str | None = Field(default=None, max_length=200)
    filters: dict = Field(default_factory=dict)


class KeywordAddIn(Camel):
    term: str = Field(min_length=3, max_length=80)


class KeywordsIn(Camel):
    keywords: str | None = Field(default=None, max_length=2000)


class KeywordsOut(Camel):
    """What was kept, in the form it will be matched, and how many more
    items now match because of it."""

    terms: list[str] = Field(default_factory=list)
    matched: int = 0
    message: str = ""


class RebuiltIssueOut(Camel):
    """A past issue read again. `html` is rebuilt from the record of what
    it carried and `note` says what that leaves out; `missing` is how many
    of its articles no longer exist."""

    issue: IssueOut
    html: str
    note: str
    missing: int = 0


class MarketTopicOut(Camel):
    topic: str
    count: int
    urgent: int = 0


class MarketHeadlineOut(Camel):
    article_id: int
    title: str
    source_name: str | None = None
    published_at: dt.datetime | None = None
    topic: str | None = None
    urgency: str | None = None


class MarketCommodityOut(Camel):
    commodity: str
    count: int
    unit: str | None = None
    latest_value: float | None = None
    latest_date: dt.date | None = None
    change: float | None = None


class MarketOut(Camel):
    """One industry's window: counts, the latest reporting, printed figures.

    No sentiment, outlook or score field exists here, and a test keeps it
    so: the page is a reading of what was published, not a view of the
    market.
    """

    slug: str
    label: str
    mine: bool = False
    article_count: int = 0
    urgent_count: int = 0
    topics: list[MarketTopicOut] = Field(default_factory=list)
    latest: list[MarketHeadlineOut] = Field(default_factory=list)
    commodities: list[MarketCommodityOut] = Field(default_factory=list)


class MarketsOut(Camel):
    items: list[MarketOut] = Field(default_factory=list)
    window_days: int = 90
    window_choices: list[int] = Field(default_factory=list)
    #: The reader's own industry slug, so the page can open on it.
    mine: str | None = None


class ImpactOut(Camel):
    """What a development may cost, as a share of monthly cost.

    `pct_low` and `pct_high` are fractions, not percentages: 0.0123 is 1.23%.
    The client formats them. Returning a pre-formatted string would make the
    number unusable for charting.
    """

    estimated: bool = False
    unestimable_reason: str | None = None
    pct_low: float | None = None
    pct_high: float | None = None
    amount_low: float | None = None
    amount_high: float | None = None
    #: ISO 4217, as the estimate was stored. Always present, so a client
    #: never has to guess what `amount_low` is counted in.
    currency: str = DEFAULT_CURRENCY
    confidence: str | None = None
    time_horizon: str | None = None
    effect_channel: str | None = None
    explanation: str | None = None
    assumptions: list[str] = Field(default_factory=list)
    actions: list[str] = Field(default_factory=list)
    formula_version: str | None = None

    @property
    def is_saving(self) -> bool:
        if self.pct_low is None or self.pct_high is None:
            return False
        return self.pct_low + self.pct_high < 0


class ImpactChangeOut(Camel):
    """One priced change, as the impact page lists it.

    `amount_low` and `amount_high` are the two ends of the band with the
    sign dropped, smallest first, because a saving is stored as a negative
    band and printing its ends in stored order reads backwards. `is_saving`
    carries the direction instead, so the client never has to infer it from
    the sign of a number it has already been handed in absolute form.
    """

    article_id: int
    title: str
    url: str
    published_at: dt.datetime | None = None
    topic: str | None = None
    amount_low: float
    amount_high: float
    pct_low: float | None = None
    pct_high: float | None = None
    currency: str = DEFAULT_CURRENCY
    #: True when this is money not spent rather than money owed.
    is_saving: bool = False
    confidence: str | None = None
    time_horizon: str | None = None
    effect_channel: str | None = None


class ImpactMonthOut(Camel):
    """One month of cost exposure, for the line.

    Months with nothing priced are present with zeroes rather than omitted.
    Closing the gap would draw a line implying costs moved steadily between
    two points a quarter apart, and "nothing we could price happened" is a
    real reading.
    """

    month: str
    low: float = 0.0
    high: float = 0.0
    changes: int = 0


class ImpactReasonOut(Camel):
    """One reason the estimator declined, and how often it gave it.

    Grouped rather than listed per article: forty articles blocked by the
    same unanswered profile question is one thing to fix, not forty.
    """

    reason: str
    count: int


class ImpactLedgerOut(Camel):
    """Everything the impact page shows.

    `ImpactLedgerOut` rather than `ImpactOut`: that name was taken years of
    commits ago by the per-event estimate the feed renders, and two shapes
    called the same thing in one schema module is a mistake waiting for
    whoever reads it next.

    **There is no expected case.** §7 asks for best, expected and worst; the
    estimator produces a band from coefficient ranges, so the ends are
    honest and a midpoint would be a figure nothing computed, carrying more
    authority than either end it came from. The client labels which end is
    the better outcome instead.

    Costs and savings are totalled separately and never netted. A diesel
    saving set against a cement rise hides both, and they are not the same
    decision.
    """

    currency: str = DEFAULT_CURRENCY
    cost_low: float = 0.0
    cost_high: float = 0.0
    saving_low: float = 0.0
    saving_high: float = 0.0
    costs: list[ImpactChangeOut] = Field(default_factory=list)
    savings: list[ImpactChangeOut] = Field(default_factory=list)
    months: list[ImpactMonthOut] = Field(default_factory=list)
    #: Why matched articles could not be priced, commonest first.
    unpriced_reasons: list[ImpactReasonOut] = Field(default_factory=list)
    unpriced_count: int = 0
    #: Matched articles looked at, priced or not. The denominator for
    #: "12 of 40 could be priced", which is the honest way to show coverage.
    considered: int = 0
    priced_count: int = 0
    #: False when the profile lacks what every formula needs. Drives the one
    #: nudge on the page; "nothing priced" with no way to fix it is a dead
    #: end rather than an empty state.
    can_price: bool = True


class ImpactFactOut(Camel):
    """One figure the estimate was worked out from, as it was stored.

    Copied into the estimate at calculation time, evidence sentence and all,
    so this answers "where did this number come from?" without a join to an
    article that may since have been re-analysed.
    """

    commodity: str | None = None
    direction: str | None = None
    magnitude: float | None = None
    unit: str | None = None
    previous_value: float | None = None
    new_value: float | None = None
    evidence: str | None = None


class ImpactCoefficientOut(Camel):
    """One dial the formula multiplied by, at the value it then had."""

    key: str
    low: float
    high: float
    #: True when an admin had changed it from the shipped default.
    edited: bool = False


class ImpactWorkingOut(Camel):
    """How one figure was arrived at.

    The audit trail the estimator has written since Phase 4 and nothing has
    ever shown. Every part of it is a stored snapshot rather than a fresh
    lookup: the facts as read, the dials at the values then in force, and
    the profile as it stood. A figure explained by today's profile and
    today's coefficients would not be an explanation of this figure.

    `assumptions` is the part to read first. §7 asks that verified figures
    be distinguishable from assumptions, and this is where that is kept.
    """

    article_id: int
    title: str | None = None
    estimated: bool = False
    unestimable_reason: str | None = None
    amount_low: float | None = None
    amount_high: float | None = None
    pct_low: float | None = None
    pct_high: float | None = None
    currency: str = DEFAULT_CURRENCY
    confidence: str | None = None
    time_horizon: str | None = None
    effect_channel: str | None = None
    explanation: str | None = None
    assumptions: list[str] = Field(default_factory=list)
    actions: list[str] = Field(default_factory=list)
    facts: list[ImpactFactOut] = Field(default_factory=list)
    coefficients: list[ImpactCoefficientOut] = Field(default_factory=list)
    #: The business profile as it was when this was computed. A dict rather
    #: than a typed shape because its keys follow the profile, and freezing
    #: them here would mean two places to change every time one is added.
    profile_snapshot: dict = Field(default_factory=dict)
    formula_version: str | None = None
    computed_at: dt.datetime | None = None


class ImplicationOut(Camel):
    """Why this matters to a business of the reader's kind, and what to do.

    Written once per (story, industry, type, country) and shared by every
    reader in that segment; the prompt carried nothing of the reader's own.
    `label` is the sentence every client must print beside it. No figure in
    the text is the model's own: each one appears in `basis`, the facts the
    reading rested on, or in their evidence sentences.
    """

    why_it_matters: str
    what_to_watch: str | None = None
    suggested_actions: list[str] = Field(default_factory=list)
    #: Ids of this article's facts the reading rested on.
    basis: list[int] = Field(default_factory=list)
    confidence: str = "low"
    label: str = "our reading, not a fact"


class EventOut(Camel):
    """One development, as the feed and the overview show it."""

    id: int
    title: str
    summary: str | None = None
    url: str
    published_at: dt.datetime | None = None
    topic: str | None = None
    category: str | None = None
    urgency: str | None = None
    source: SourceOut | None = None
    #: Why this reached this reader, in words. Never "matched: dependency".
    why: str = ""
    match_reason: str | None = None
    matched_value: str | None = None
    read: bool = False
    saved: bool = False
    #: Matched after the reader's last visit (app/users/visits.py).
    is_new: bool = False
    #: The reader's verdict: "useful", "not_relevant" or null.
    feedback: str | None = None
    #: The team's own note and labels on this item.
    note: str | None = None
    tags: list[str] = Field(default_factory=list)
    facts: list[FactOut] = Field(default_factory=list)
    impact: ImpactOut | None = None
    #: Present only where a reading exists and says something. Never filler.
    implication: ImplicationOut | None = None


class RegulationOut(Camel):
    id: int
    country: str
    source: str
    number: str
    title: str
    summary: str | None = None
    url: str
    issued_on: dt.date | None = None
    effective_on: dt.date | None = None
    sectors: list[str] = Field(default_factory=list)


class RegulationCoverageOut(Camel):
    country: str
    source: str | None = None
    licence: str | None = None
    note: str | None = None


class TenderOut(Camel):
    id: int
    country: str
    source: str
    title: str
    buyer: str | None = None
    category: str | None = None
    url: str
    closes_at: dt.datetime
    days_left: int
    matched_term: str
    watching: bool = False
    value_amount: float | None = None
    value_currency: str | None = None


class TendersOut(Camel):
    items: list[TenderOut] = Field(default_factory=list)
    coverage: list[RegulationCoverageOut] = Field(default_factory=list)
    terms: list[str] = Field(default_factory=list)


class RegulationsOut(Camel):
    items: list[RegulationOut] = Field(default_factory=list)
    coverage: list[RegulationCoverageOut] = Field(default_factory=list)


class CalendarEventOut(Camel):
    """One scheduled event from an official calendar. Never a prediction."""

    country: str
    kind: str
    kind_label: str
    title: str
    date: dt.date
    source_name: str
    source_url: str
    verified_on: dt.date
    note: str | None = None


class WeeklyBriefItemOut(Camel):
    article_id: int
    title: str
    why: str
    urgent: bool = False
    source: str | None = None
    published_at: dt.datetime | None = None


class WeeklyBriefOut(Camel):
    """One page: the week's top developments, the cost range, what is next."""

    business: str
    week_ending: dt.date
    currency: str
    items: list[WeeklyBriefItemOut] = Field(default_factory=list)
    exposure_low: float = 0.0
    exposure_high: float = 0.0
    priced: int = 0
    can_price: bool = False
    total_items: int = 0
    urgent_count: int = 0
    upcoming: list[CalendarEventOut] = Field(default_factory=list)
    #: Set only on a shared copy: when its link stops working.
    shared_until: dt.datetime | None = None
    #: Set only on the owner's copy: when the newest share link expires,
    #: while one may still be live, so the page can offer to stop sharing.
    link_live_until: dt.datetime | None = None


class ShareLinkOut(Camel):
    path: str
    expires_at: dt.datetime


class TelegramOut(Camel):
    """Whether Telegram exists here, and whether this person connected it."""

    available: bool
    connected: bool = False
    bot_link: str | None = None
    #: Present just after asking to connect: send the bot "/start CODE".
    code: str | None = None
    code_expires_at: dt.datetime | None = None


class PushOut(Camel):
    """Whether browser notifications exist here, and in how many of this
    person's browsers they are on."""

    available: bool
    public_key: str | None = None
    browsers: int = 0


class PushSubscriptionIn(Camel):
    endpoint: str = Field(min_length=10, max_length=1000)
    p256dh: str = Field(default="", max_length=200)
    auth: str = Field(default="", max_length=100)


class TeamMemberOut(Camel):
    id: int
    email: str
    name: str | None = None


class TeamInviteOut(Camel):
    id: int
    email: str
    expires_at: dt.datetime


class TeamInviteCreatedOut(TeamInviteOut):
    #: The link the owner sends; the token in it is shown once.
    path: str


class TeamInviteIn(Camel):
    email: str = Field(min_length=3, max_length=320)


class AuditEntryOut(Camel):
    at: dt.datetime
    who: str
    action: str
    detail: dict = Field(default_factory=dict)


class TeamOut(Camel):
    owner_email: str
    you_are: str
    members: list[TeamMemberOut] = Field(default_factory=list)
    invites: list[TeamInviteOut] = Field(default_factory=list)
    audit: list[AuditEntryOut] = Field(default_factory=list)


class WhatIfScenarioOut(Camel):
    key: str
    label: str
    #: "percent" or "percentage_points": how the change is entered.
    unit: str


class WhatIfOut(Camel):
    """A hypothetical, priced by the same formula as a real estimate."""

    scenarios: list[WhatIfScenarioOut] = Field(default_factory=list)
    #: What the business buys, for the "something you buy" scenario.
    commodities: list[str] = Field(default_factory=list)
    impact: ImpactOut | None = None


class PriceWatchOut(Camel):
    id: int
    commodity: str
    unit: str | None = None
    direction: str
    threshold: float
    active: bool
    created_at: dt.datetime
    triggered_at: dt.datetime | None = None
    triggered_value: float | None = None
    #: The feed item whose verified figure fired it.
    triggered_article_id: int | None = None


class PriceWatchIn(Camel):
    commodity: str = Field(min_length=1, max_length=80)
    direction: str = Field(pattern="^(above|below)$")
    threshold: float = Field(gt=0, lt=1e12)
    unit: str | None = Field(default=None, max_length=40)


class CalendarOut(Camel):
    """What to watch next, for the reader's markets."""

    days: int
    items: list[CalendarEventOut] = Field(default_factory=list)
    #: Markets the reader follows that we hold no official calendar for.
    #: The page says so rather than showing an empty week as a quiet one.
    markets_without_calendar: list[str] = Field(default_factory=list)


class SearchHitOut(Camel):
    """One thing the command palette can jump to."""

    kind: str  # "company", "price" or "item"
    label: str
    href: str
    detail: str | None = None


class SearchOut(Camel):
    """What `GET /search` found, grouped by kind, each group short."""

    q: str
    companies: list[SearchHitOut] = Field(default_factory=list)
    prices: list[SearchHitOut] = Field(default_factory=list)
    items: list[SearchHitOut] = Field(default_factory=list)


class FeedOut(Camel):
    items: list[EventOut] = Field(default_factory=list)
    total: int = 0
    offset: int = 0
    limit: int = 25


# -- overview ----------------------------------------------------------------


class IndicatorPoint(Camel):
    date: dt.date
    value: float


class IndicatorOut(Camel):
    """One figure this business depends on, as a series.

    Points come straight from `extracted_facts`, so every one was printed in
    an article and verified against its text. A series with fewer than two
    points is returned with `plottable` false rather than drawn as a flat
    line, which would assert a stability the data does not show.
    """

    commodity: str
    label: str
    unit: str | None = None
    because: str | None = None
    points: list[IndicatorPoint] = Field(default_factory=list)
    change: float | None = None
    direction: str = "unchanged"
    plottable: bool = False


class DailyCountOut(Camel):
    """One day of a reader's matches, for a sparkline."""

    date: dt.date
    total: int = 0
    urgent: int = 0
    specific: int = 0


class OverviewStatsOut(Camel):
    total_items: int = 0
    urgent_count: int = 0
    specific_count: int = 0
    #: A fortnight of daily counts, oldest first, and the week before this
    #: one's totals: what Today's sparklines and trend arrows are drawn from.
    daily: list[DailyCountOut] = Field(default_factory=list)
    previous_total: int = 0
    previous_urgent: int = 0
    previous_specific: int = 0
    priced_count: int = 0
    #: Summed across *distinct changes*, not articles: several outlets
    #: reporting one price revision are counted once.
    exposure_pct_low: float = 0.0
    exposure_pct_high: float = 0.0
    exposure_amount_low: float = 0.0
    exposure_amount_high: float = 0.0
    #: ISO 4217, the business's own currency. What the two figures above are
    #: counted in.
    currency: str = DEFAULT_CURRENCY
    can_price: bool = True


class CompanyMentionOut(Camel):
    id: int
    name: str
    mentions: int = 0
    latest_headline: str | None = None
    latest_article_id: int | None = None


class OverviewOut(Camel):
    stats: OverviewStatsOut
    risks: list[EventOut] = Field(default_factory=list)
    opportunities: list[EventOut] = Field(default_factory=list)
    recent: list[EventOut] = Field(default_factory=list)
    indicators: list[IndicatorOut] = Field(default_factory=list)
    companies: list[CompanyMentionOut] = Field(default_factory=list)


# -- competitors -------------------------------------------------------------


class DevelopmentOut(Camel):
    """Something a watched company was reported to have done.

    `evidence` and `article_id` are not optional in spirit: the row cannot
    exist without an article, and the sentence is what the interface prints
    under the claim. `verification` separates what an article said from our
    reading of it.
    """

    id: int
    kind: str
    verification: str
    headline: str
    evidence: str | None = None
    location: str | None = None
    occurred_on: dt.date | None = None
    amount: float | None = None
    amount_unit: str | None = None
    article_id: int
    article_title: str | None = None
    source_name: str | None = None
    #: Which watched company this is about. Set on the list that spans every
    #: company, so a client can lay them side by side; absent on the
    #: per-company route, where it would only repeat the URL.
    company_id: int | None = None
    company_name: str | None = None


class CompetitorOut(Camel):
    id: int
    name: str
    relationship: str
    #: suggested | confirmed | rejected. A suggestion is a question, and the
    #: client must not render one as a competitor.
    status: str
    sector: str | None = None
    website: str | None = None
    head_office: str | None = None
    notes: str | None = None
    #: Why it was proposed, when it was. Shown beside the question.
    suggestion_note: str | None = None
    #: How it competes: direct, indirect, emerging, substitute, unknown.
    competitor_type: str = "unknown"
    #: Whether this is somebody they actually compete with ("peer") or a
    #: market leader shown for context ("major"). A separate axis from the
    #: type above, which says how a company competes and not whether the
    #: reader is in the same fight: a six-van courier and Pakistan Post are
    #: both in logistics. "unknown" for anything classified before this
    #: existed, and the client must not render that as either.
    scale: str = "unknown"
    #: `observed` means an article we hold named this company and
    #: `evidence_article_id` points at it. `verified` means a web search
    #: found it and its own homepage, which we fetched, names it;
    #: `evidence_url` is that page. `unverified` means the model
    #: produced the name and we have no record of our own. The client must
    #: show the difference: it is the brief's rule that Groq is the analysis
    #: engine rather than the source of truth, made visible.
    evidence_level: str = "unverified"
    evidence_article_id: int | None = None
    evidence_url: str | None = None
    evidence_snippet: str | None = None
    #: 0-1, how well the model judged the overlap. A match score, never a
    #: probability that the company exists.
    confidence: float | None = None
    location: str | None = None
    mentions: int = 0
    development_count: int = 0
    latest: DevelopmentOut | None = None
    #: The weekly website check: unchecked | ok | moved | unreachable |
    #: name_missing, when it last ran, and when the corpus last named the
    #: company. `flags` is what the page should say about it -- "website
    #: unreachable for 3 weekly checks", "no news mention for 200 days" --
    #: derived on the server so every client says the same thing. A flag
    #: is a note; the company stays watched until the reader decides.
    verification_status: str = "unchecked"
    last_verified_at: dt.datetime | None = None
    last_mentioned_at: dt.datetime | None = None
    flags: list[str] = Field(default_factory=list)


class SocialPostOut(Camel):
    """One post a competitor published, as collected through a platform API.

    `url` is required for the same reason an article id is required on a
    development: a claim about what a competitor is doing has to be
    checkable against the thing they actually published.
    """

    id: int
    url: str
    title: str | None = None
    body: str | None = None
    published_at: dt.datetime | None = None
    #: Null where the platform does not expose it. Null is not zero, and the
    #: client must not render it as one.
    view_count: int | None = None
    like_count: int | None = None
    comment_count: int | None = None


class SocialProfileOut(Camel):
    """One verified account, and whether anything can be read from it.

    `collection_limitation` is the field that stops this being a disappointing
    panel. An account with no posts behind it is the normal case -- three of
    the five platforms forbid or charge for reading, and a fourth needs a key
    somebody has not created yet -- and the difference between those is the
    only thing a reader can act on. Empty means collection is possible and
    has simply not happened yet.
    """

    id: int
    platform: str
    platform_label: str
    handle: str
    url: str
    #: declared | unverified | rejected. Only `declared` is shown as the
    #: company's own, and it means their website links to it.
    verification: str
    #: The page on the company's own site that linked this account. Present
    #: on every declared profile, so "how do you know?" always has an answer.
    evidence_url: str | None = None
    evidence_note: str | None = None
    verified_at: dt.datetime | None = None
    #: Why nothing has been collected, in words a reader can act on. Empty
    #: when the platform permits collection.
    collection_limitation: str = ""
    #: What it would take to turn collection on, where that is not simply a
    #: key. Empty when there is nothing to arrange.
    setup_required: str = ""
    post_count: int = 0


class SocialFindingOut(Camel):
    """Something a competitor said about itself, read out of its own post.

    `post_id` and `post_url` are not decoration. The finding is the model's
    one-line reading and `evidence` is the words it read it from; both are
    worth little without the upload a reader can open and check. The row
    cannot exist without one -- `social_findings.social_post_id` is NOT NULL
    -- so the client may rely on the link being there.

    **This is what the company said, not what happened.** A post is
    first-party and promotional, which makes it good evidence that an
    announcement was made and weak evidence that it was true. `verification`
    separates a plainly stated claim from the model's reading of one, but
    even `reported` here means *they said this*. An interface that renders
    these as established facts is misreading the field.
    """

    id: int
    kind: str
    #: reported | assessed. See the class docstring: neither means confirmed.
    verification: str
    headline: str
    #: The words from the post that support it, checked against the post
    #: before the row was written.
    evidence: str | None = None
    location: str | None = None
    occurred_on: dt.date | None = None
    post_id: int
    post_url: str
    platform: str
    platform_label: str


class EngagementFigureOut(Camel):
    """One metric, with its own denominator attached.

    `counted` is how many posts carried this metric at all. A typical view
    count drawn from two posts out of twenty is a different claim from one
    drawn from all twenty, and a figure that does not say which invites the
    reader to assume the second.
    """

    typical: float
    counted: int


class SocialEngagementOut(Camel):
    """What a competitor's audience did with what they posted.

    Arithmetic over stored metrics, with no model involved. Every field is
    optional because every one of them can be genuinely unknown: a platform
    that returns no view counts, a channel with two uploads, a window too
    short to have a rhythm. `limitation` says which, because a blank figure
    and a figure of zero look the same and mean opposite things.

    `typical` is a median rather than a mean, deliberately. One video that
    travelled is not what a channel usually gets.
    """

    posts_counted: int
    window_days: int | None = None
    #: The typical gap between uploads. Once a week is a different competitor
    #: from once a quarter, and that is what "how active are they" means.
    cadence_days: float | None = None

    views: EngagementFigureOut | None = None
    likes: EngagementFigureOut | None = None
    comments: EngagementFigureOut | None = None

    #: "rising", "falling" or "steady". Null when there is not enough to say,
    #: which is a state the interface must render rather than default.
    direction: str | None = None
    #: The size of that move, as a fraction. Carried with the direction and
    #: never instead of it.
    change: float | None = None

    best_post_id: int | None = None
    best_post_url: str | None = None
    best_post_views: int | None = None

    limitation: str = ""


class CompanyNoticeOut(Camel):
    """A notice a watched company has put on its own website.

    `text` is their wording, never ours: no model wrote it, and `url` is the
    page it was taken from so a reader can check. `gone_at` is null while it
    is still showing, and a reader should be told which -- a disruption that
    ended last week is a different fact from one running today.
    """

    id: int
    url: str
    text: str
    first_seen_at: dt.datetime
    last_seen_at: dt.datetime
    gone_at: dt.datetime | None = None
    still_up: bool = True


class LatestPostOut(Camel):
    """One post a live Google search surfaced, shown to the reader who asked
    and stored nowhere."""

    platform: str
    platform_label: str
    url: str
    account: str | None = None
    text: str = ""
    published_at: dt.datetime | None = None
    by_company: bool = True
    #: "search" when the link was among the search results Gemini cited;
    #: "model" when the model wrote it without a source behind it.
    origin: str = "search"
    #: The words to print beside the post, from `origin`.
    origin_label: str = "found by Google Search"


class LatestPostsOut(Camel):
    """The answer to "Check latest posts": transient by design.

    Nothing in it is stored, cached, reused across readers or analysed
    later, because the Gemini API terms forbid all four for grounded
    results. `search_suggestions_html` is Google's Search Suggestions block
    and must be rendered as returned. `limited` is the honest "try
    tomorrow", not an error.
    """

    company_id: int
    checked_at: dt.datetime | None = None
    posts: list[LatestPostOut] = Field(default_factory=list)
    summary: str = ""
    summary_label: str = "AI summary of search results"
    search_suggestions_html: str | None = None
    search_queries: list[str] = Field(default_factory=list)
    limitation: str = ""
    limited: bool = False


class CompetitorSocialOut(Camel):
    """A competitor's accounts and what has been collected from them.

    Website notices ride on the same payload because they answer the same
    question the panel asks -- what is this company announcing -- and come
    from the same authority, the company's own site. A separate round trip
    per competitor would double the page's requests to say one more thing.
    """

    company_id: int
    profiles: list[SocialProfileOut] = Field(default_factory=list)
    posts: list[SocialPostOut] = Field(default_factory=list)
    findings: list[SocialFindingOut] = Field(default_factory=list)
    #: What their website says, still-showing first. See CompanyNoticeOut.
    notices: list[CompanyNoticeOut] = Field(default_factory=list)
    #: Why there are none, when there are none: no website on file is a
    #: different state from a site we read and found quiet.
    notices_limitation: str = ""
    #: Arithmetic over the metrics stored against the posts above. Null when
    #: nothing has been collected, because the panel already has a sentence
    #: for that and a shape full of nulls would only repeat it.
    engagement: SocialEngagementOut | None = None
    #: Said plainly when there is nothing at all: no website on file, or a
    #: site that links no accounts. Not an error -- a perfectly ordinary
    #: state that the interface should explain rather than render as blank.
    limitation: str = ""
    #: Why there are no findings, when there are posts to have read. Posts
    #: collected but not yet analysed is a different state from posts
    #: analysed and found to contain nothing, and only the first is anybody's
    #: to act on. Empty when findings are present.
    findings_limitation: str = ""


class CompetitorsOut(Camel):
    confirmed: list[CompetitorOut] = Field(default_factory=list)
    suggested: list[CompetitorOut] = Field(default_factory=list)
    developments: list[DevelopmentOut] = Field(default_factory=list)
    discovery_available: bool = False

    #: The window these developments were read from, and what else may be
    #: asked for. Served rather than hard-coded in the client so the control
    #: cannot offer a range the server would reject.
    window_days: int = 90
    window_choices: list[int] = Field(default_factory=list)
    #: "newest" or "oldest". Somebody catching up on a competitor they have
    #: just started watching reads forwards; somebody checking the week reads
    #: back. Same query, reversed.
    sort: str = "newest"

    #: Why the timeline is empty, when it is. Four states look identical from
    #: a blank panel -- nothing watched, nothing collected that names them,
    #: named but not yet read, read and nothing happened -- and only one is
    #: anybody's to act on. Empty when there are developments to show.
    developments_limitation: str = ""


# -- the assistant -----------------------------------------------------------


class AskIn(Camel):
    question: str = Field(min_length=4, max_length=500)


class AskSourceOut(Camel):
    index: int
    article_id: int
    title: str
    source_name: str | None = None
    published_at: dt.datetime | None = None


class AskOut(Camel):
    ok: bool = False
    answer: str = ""
    confident: bool = True
    sources: list[AskSourceOut] = Field(default_factory=list)
    error: str = ""


# -- generic -----------------------------------------------------------------


class OkOut(Camel):
    ok: bool = True
    message: str = ""


class IndustryOut(Camel):
    """One industry, and what a business in it is exposed to.

    Served so that onboarding can offer what a sector buys as a list to tick
    rather than a box to fill. The two are not the same question: a box
    collects "diesel, tyres, lubricants" from somebody who thought of three
    things, and a list collects the seven we know move that sector's costs --
    including the four they would not have typed.

    The commodities are the ones the extractor matches a price move against,
    so a tick here is the difference between a fuel revision being priced for
    this reader and being filed under "we cannot estimate this".
    """

    value: str
    label: str
    commodities: list[str] = Field(default_factory=list)


# -- settings ----------------------------------------------------------------
#
# The settings page is seven forms that happen to share a screen, and they are
# kept as seven routes rather than one `PUT /settings` for the reason the
# Jinja page kept them as seven: saving one must not overwrite another. A
# single payload means a client that omits a field it never showed silently
# clears it, and the field somebody loses that way is the one they could not
# see.


class ChoiceOut(Camel):
    """A value and the words to show for it.

    The labels come from the server because the enums do. A client holding
    its own copy of them is a copy that goes stale on the day one changes.
    """

    value: str
    label: str


class ActiveSessionOut(Camel):
    """One live sign-in, for the "where am I signed in" list.

    `current` is which of them is reading the page. Without it the list is a
    row of near-identical lines and no way to tell which one to keep.
    """

    id: str
    created_at: dt.datetime
    last_seen_at: dt.datetime | None = None
    ip_address: str | None = None
    user_agent: str | None = None
    current: bool = False


class BriefItemOut(Camel):
    title: str
    why: str = ""


class BriefOut(Camel):
    """Our reading of a business, before anybody has agreed to it.

    `awaiting_review` is the whole point of the shape. Nothing in here
    affects what a user is sent until they tick a box and accept it, and the
    interface has to be able to say so.
    """

    summary: str | None = None
    commodities: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    risks: list[BriefItemOut] = Field(default_factory=list)
    opportunities: list[BriefItemOut] = Field(default_factory=list)
    awaiting_review: bool = False
    generated_at: dt.datetime | None = None


class EmailSettingsOut(Camel):
    digest_enabled: bool = True
    immediate_alerts_enabled: bool = True
    digest_hour: int = 8
    digest_frequency: str = "daily"
    digest_weekday: int = 0
    #: Null: every section.
    digest_sections: list[str] | None = None
    section_choices: list[dict] = Field(default_factory=list)
    quiet_start: int | None = None
    quiet_end: int | None = None
    #: The zone the hour is read in, and the zones this business may pick
    #: from (its country's; one for most markets, several for the United
    #: States and Australia).
    timezone: str = ""
    timezone_label: str = ""
    timezone_choices: list[str] = Field(default_factory=list)
    #: Why we are not emailing them, when we are not. "unsubscribed" is their
    #: own doing and turning email back on clears it; "bounced" is the
    #: address being broken, and sending to it again damages our standing
    #: with every mailbox provider, so that one is not clearable from here.
    suppressed_reason: str | None = None


class InterestsOut(Camel):
    topics: list[ChoiceOut] = Field(default_factory=list)
    chosen_topics: list[str] = Field(default_factory=list)
    common_cities: list[str] = Field(default_factory=list)
    chosen_cities: list[str] = Field(default_factory=list)


class CostProfileOut(Camel):
    """What the impact estimator works from.

    Every figure here is nullable and several are routinely null. The
    estimator says which ones it is missing rather than guessing, so an
    unanswered question is a real state and not a zero.
    """

    pct_raw_materials: float = 0
    pct_fuel_transport: float = 0
    pct_energy: float = 0
    pct_labour: float = 0
    pct_other: float = 0
    pct_imported_materials: float = 0
    pct_usd_exposure: float = 0
    monthly_revenue: float | None = None
    borrowings: float | None = None
    has_foreign_debt: bool = False
    currency: str = DEFAULT_CURRENCY


class BusinessSettingsOut(Camel):
    full_name: str = ""
    company_name: str | None = None
    phone: str | None = None
    industry: str | None = None
    size: str | None = None
    revenue_range: str | None = None
    main_products: str | None = None
    main_materials: str | None = None
    #: The home market, read-only here, and the other markets this business
    #: follows, which the form edits. `market_choices` is every launched
    #: market a business may add.
    country: str = DEFAULT_COUNTRY
    markets: list[str] = Field(default_factory=list)
    market_choices: list[ChoiceOut] = Field(default_factory=list)


class SettingsOut(Camel):
    """Everything the settings page shows, in one request.

    One `GET` rather than seven, because the page renders as a whole and
    seven round trips would paint it in pieces. The writes stay separate for
    the opposite reason: they happen one form at a time.
    """

    email: EmailSettingsOut
    interests: InterestsOut
    business: BusinessSettingsOut
    costs: CostProfileOut
    industries: list[ChoiceOut] = Field(default_factory=list)
    sizes: list[ChoiceOut] = Field(default_factory=list)
    revenue_ranges: list[ChoiceOut] = Field(default_factory=list)
    sessions: list[ActiveSessionOut] = Field(default_factory=list)
    brief: BriefOut | None = None
    #: Whether a reading can be asked for at all. Without a key the button
    #: would fail rather than do nothing, so the page says why instead.
    brief_available: bool = False


class EmailSettingsIn(Camel):
    digest_enabled: bool = True
    immediate_alerts_enabled: bool = True
    digest_hour: int = Field(default=8, ge=0, le=23)
    digest_frequency: str | None = Field(default=None, max_length=10)
    digest_weekday: int | None = Field(default=None, ge=0, le=6)
    digest_sections: list[str] | None = None
    quiet_start: int | None = Field(default=None, ge=0, le=23)
    quiet_end: int | None = Field(default=None, ge=0, le=23)
    #: Whether quiet_start/quiet_end were sent; both null with this true
    #: turns quiet hours off.
    set_quiet: bool = False
    #: An IANA zone name. Omitted keeps what is set; a name the system does
    #: not know is refused rather than stored.
    timezone: str | None = Field(default=None, max_length=64)


class InterestsIn(Camel):
    topics: list[str] = Field(default_factory=list)
    cities: list[str] = Field(default_factory=list)


class BusinessSettingsIn(Camel):
    full_name: str | None = Field(default=None, max_length=160)
    company_name: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=40)
    industry: str | None = Field(default=None, max_length=80)
    size: str | None = None
    revenue_range: str | None = None
    main_products: str | None = Field(default=None, max_length=2000)
    main_materials: str | None = Field(default=None, max_length=2000)
    #: Other markets this business follows, as country codes. Omitted (not
    #: sent) leaves them alone; an empty list clears them. Codes that are
    #: not launched are dropped, not stored.
    markets: list[str] | None = None


class CostProfileIn(Camel):
    """Percentages are clamped rather than rejected.

    The columns have CHECK constraints behind them, so a hand-edited request
    sending 500 should produce a sensible number rather than a 500 page. And
    a mix adding up to 95 is accepted on purpose: the shortfall is reported
    in the estimate's assumptions, and a form refusing to save until the
    figures total exactly a hundred is a form people abandon.
    """

    pct_raw_materials: float | None = None
    pct_fuel_transport: float | None = None
    pct_energy: float | None = None
    pct_labour: float | None = None
    pct_other: float | None = None
    pct_imported_materials: float | None = None
    pct_usd_exposure: float | None = None
    monthly_revenue: float | None = None
    borrowings: float | None = None
    has_foreign_debt: bool = False


class PasswordChangeIn(Camel):
    current_password: str = Field(max_length=1024)
    new_password: str = Field(max_length=1024)


class AccountDeleteIn(Camel):
    """The password again, so a page left open cannot delete an account."""

    password: str = Field(max_length=1024)


class BriefAcceptIn(Camel):
    """Exactly the boxes they ticked, never the whole list.

    The brief's rule is that AI-generated information is reviewed before it
    is acted on. This payload is where that rule is enforced: what is not in
    it was not accepted.
    """

    keywords: list[str] = Field(default_factory=list)
    commodities: list[str] = Field(default_factory=list)


# -- onboarding --------------------------------------------------------------


class OnboardingIn(Camel):
    """What the progressive onboarding form sends.

    Everything but the industry is optional. The brief asks for skippable
    fields, and the product's own position is that a form refusing to save
    until it is perfect is a form people abandon halfway.

    Validated here as well as in the browser. A Zod schema is a courtesy to
    the person typing; it is not a control, because nothing stops a client
    sending whatever it likes.
    """

    full_name: str | None = Field(default=None, max_length=160)
    phone: str | None = Field(default=None, max_length=40)

    company_name: str | None = Field(default=None, max_length=200)
    website: str | None = Field(default=None, max_length=300)
    industry: str = Field(min_length=1, max_length=80)
    sub_industry: str | None = Field(default=None, max_length=120)
    business_type: str | None = None
    #: ISO 3166-1 alpha-2. Optional and defaulted to Pakistan, because it is
    #: the only launched market and the form does not yet ask. An
    #: unrecognised or unlaunched code is rejected by the route rather than
    #: silently accepted -- a business told it is signed up for a market we
    #: cannot collect for would get an empty feed and no explanation.
    country: str | None = Field(default=None, min_length=2, max_length=2)
    #: Other markets this business sells into or buys from, as country
    #: codes. Only launched markets are kept; the home country is implied.
    markets: list[str] = Field(default_factory=list)
    #: An IANA zone. Omitted means "work it out from the city", which is
    #: what the form does; the settings page lets it be changed.
    timezone: str | None = Field(default=None, max_length=64)
    primary_city: str | None = Field(default=None, max_length=120)
    #: Areas inside the primary city -- an industrial estate, a trade
    #: district -- comma-separated. Stored as places the reader operates in,
    #: the same as cities, because the matcher reads places out of articles.
    areas: str | None = Field(default=None, max_length=500)
    operating_regions: str | None = Field(default=None, max_length=500)
    size: str | None = None

    description: str | None = Field(default=None, max_length=2000)
    products: str | None = Field(default=None, max_length=2000)
    target_customers: str | None = Field(default=None, max_length=500)
    sales_model: str | None = None
    target_markets: str | None = Field(default=None, max_length=500)
    known_competitors: str | None = Field(default=None, max_length=1000)
    #: Company names, comma-separated. Kept apart from `supply_dependencies`
    #: because a supplier is a company and a dependency is a thing: the first
    #: becomes a watched company, the second a commodity to match price news
    #: against. Merging them fed company names to the commodity matcher,
    #: where they could never match anything.
    suppliers: str | None = Field(default=None, max_length=1000)
    supply_dependencies: str | None = Field(default=None, max_length=1000)
    #: What they are trying to achieve. §2 asks for it and nothing collected
    #: it. Free text on purpose: an objective does not fit a dropdown, and it
    #: is read by the profiler rather than matched on.
    objectives: str | None = Field(default=None, max_length=1000)
    commodities: str | None = Field(default=None, max_length=1000)
    challenges: str | None = Field(default=None, max_length=1000)

    priorities: list[str] = Field(default_factory=list)
    keywords: str | None = Field(default=None, max_length=1000)


# -- what a business depends on ----------------------------------------------


class DependencyOut(Camel):
    """One thing a business buys or pays for, and whether we hold a price.

    `observations` is the count in the requested window and may be zero. That
    is a normal state, not a failure, and the client shows "no price data
    yet" rather than hiding the row: a builder who buys bricks depends on
    bricks whether or not a newspaper has printed a brick price this quarter.
    """

    slug: str
    label: str
    category: str
    unit: str | None = None
    #: "industry" (our guess from their sector), "profile" (what they typed at
    #: sign-up) or "user" (added later). Shown so a suggestion reads as one.
    source: str = "industry"
    enabled: bool = True
    observations: int = 0
    latest_value: float | None = None
    change: float | None = None
    direction: str = "unchanged"


class DependenciesOut(Camel):
    industry: str | None = None
    industry_label: str | None = None
    range_key: str = "3m"
    ranges: list[str] = Field(default_factory=list)
    items: list[DependencyOut] = Field(default_factory=list)
    #: Everything in the catalogue for this industry that is not already on
    #: their list, so "add" can suggest rather than demand free text.
    available: list[DependencyOut] = Field(default_factory=list)


class ObservationOut(Camel):
    """One price, read out of one article, on one day."""

    date: dt.date
    value: float
    unit: str | None = None
    article_id: int
    source_name: str = ""
    evidence: str | None = None
    corroborations: int = 1


class DependencyHistoryOut(Camel):
    """A dependency's price over time.

    `points` may be empty. The client must render that as "no price data
    collected yet" and draw nothing -- never a flat line, never a placeholder
    series. `searched_terms` is returned so the empty state can say what was
    looked for, which turns a dead end into something a reader can act on.
    """

    slug: str
    label: str
    unit: str | None = None
    category: str = "material"
    range_key: str = "3m"
    ranges: list[str] = Field(default_factory=list)
    points: list[ObservationOut] = Field(default_factory=list)
    searched_terms: list[str] = Field(default_factory=list)

    latest: ObservationOut | None = None
    previous: ObservationOut | None = None
    change: float | None = None
    window_change: float | None = None
    direction: str = "unchanged"
    has_data: bool = False
    plottable: bool = False


class DependencyToggleIn(Camel):
    enabled: bool = True


class DependencyAddIn(Camel):
    label: str = Field(min_length=2, max_length=120)

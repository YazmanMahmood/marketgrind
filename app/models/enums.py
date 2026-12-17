"""Every fixed vocabulary in MarketGrind.

These are the lists the language model is constrained to, the lists the user
interface colours by, and the lists the impact formulas switch on. They are in
one file so that adding a topic is a single, visible change rather than a hunt
through the codebase.

Values are lowercase snake_case strings and are stored in the database exactly
as written here. Changing an existing value means writing a migration that
updates the stored rows -- so add, prefer not to rename.
"""

from __future__ import annotations

from enum import StrEnum


class Topic(StrEnum):
    """What an article is about. Fixed list -- Groq must choose one of these.

    IMPACT_QUANTIFIABLE below records which of these the Phase 8 estimator can
    put numbers against. Everything else gets a qualitative impact only, which
    is honest rather than a guess dressed up as arithmetic.
    """

    FUEL = "fuel"
    EXCHANGE_RATE = "exchange_rate"
    INTEREST_RATE_SBP = "interest_rate_sbp"
    TAX_FBR = "tax_fbr"
    IMPORT_DUTY_CUSTOMS = "import_duty_customs"
    SANCTIONS = "sanctions"
    SUPPLY_DISRUPTION = "supply_disruption"
    ROAD_CLOSURE_PROTEST = "road_closure_protest"
    COMMODITY_PRICES = "commodity_prices"
    REGULATION_SECP = "regulation_secp"
    STOCK_MARKET_PSX = "stock_market_psx"
    ENERGY_TARIFFS = "energy_tariffs"
    TENDERS = "tenders"
    OTHER = "other"


#: The topics Phase 8 computes a money range for. The rest are qualitative.
IMPACT_QUANTIFIABLE: frozenset[Topic] = frozenset(
    {
        Topic.FUEL,
        Topic.EXCHANGE_RATE,
        Topic.IMPORT_DUTY_CUSTOMS,
        Topic.TAX_FBR,
        Topic.INTEREST_RATE_SBP,
        Topic.COMMODITY_PRICES,
    }
)


class Category(StrEnum):
    """Which part of the economy a story sits in."""

    ECONOMY = "economy"
    ENERGY = "energy"
    TAX = "tax"
    TRADE = "trade"
    CONSTRUCTION = "construction"
    AUTO = "auto"
    TEXTILE = "textile"
    FMCG = "fmcg"
    BANKING = "banking"
    TECH = "tech"
    LOGISTICS = "logistics"
    OTHER = "other"


class EventType(StrEnum):
    """What kind of thing happened. Drives wording and the impact formulas."""

    PRICE_CHANGE = "price_change"
    RATE_DECISION = "rate_decision"
    POLICY_CHANGE = "policy_change"
    REGULATION = "regulation"
    DUTY_CHANGE = "duty_change"
    SANCTION = "sanction"
    SUPPLY_DISRUPTION = "supply_disruption"
    PROTEST_CLOSURE = "protest_closure"
    TENDER_NOTICE = "tender_notice"
    COMPANY_NEWS = "company_news"
    DATA_RELEASE = "data_release"
    OTHER = "other"


class Urgency(StrEnum):
    """HIGH triggers an immediate email. The rest wait for the daily digest."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class Sentiment(StrEnum):
    POSITIVE = "positive"
    NEUTRAL = "neutral"
    NEGATIVE = "negative"


class Direction(StrEnum):
    """Which way a number moved. Part of the facts Groq extracts."""

    UP = "up"
    DOWN = "down"
    UNCHANGED = "unchanged"


class SourceMethod(StrEnum):
    """How a source is collected."""

    RSS = "rss"
    HTML = "html"
    PDF = "pdf"
    #: A listed company's page on the Pakistan Stock Exchange data portal,
    #: where every material announcement it is obliged to make is posted
    #: with a date and a title. First-party and dated; see `PsxSource`.
    PSX = "psx"
    #: A saved search over GDELT's index of the world's news: a company by
    #: its names, or a market's industry topics in that country's outlets.
    #: Metadata only, read from the publisher afterwards; see `app/sources/gdelt.py`.
    GDELT = "gdelt"


class SourceStatus(StrEnum):
    """The health of a source, as shown on the admin source monitor."""

    UNKNOWN = "unknown"          # never fetched yet
    OK = "ok"
    SLOW = "slow"                # responds, but well over its usual time
    BLOCKED = "blocked"          # 403 / robots.txt disallows us
    FAILING = "failing"          # repeated errors
    UNSUPPORTED = "unsupported"  # verified: no usable feed or page


class ExtractionStatus(StrEnum):
    """Whether we have the article's own text, and if not, why not.

    An RSS feed gives a headline and a link, never the article. The figures a
    business needs -- the Rs2 on a litre of petrol, the duty in a new SRO --
    live in the body, so the body has to be fetched separately. This records
    how that went, per article, because "we are analysing headlines" is a
    failure that looks exactly like success: summaries still come back, topics
    are still right, and no figure is ever found.
    """

    PENDING = "pending"          # collected; the page has not been fetched yet
    DONE = "done"                # body extracted and stored
    EMPTY = "empty"              # fetched, but nothing usable came out of it
    FAILED = "failed"            # network or HTTP error; retryable
    DISALLOWED = "disallowed"    # robots.txt says no. Never retried.
    SKIPPED = "skipped"          # deliberately not fetched; see body_error


class AnalysisStatus(StrEnum):
    """Where an article is in the pipeline."""

    PENDING = "pending"            # collected, waiting for Groq
    SKIPPED = "skipped"            # keyword pre-filter dropped it; no LLM call
    DONE = "done"
    FAILED = "failed"              # Groq returned nothing usable; retryable


class TranslationStatus(StrEnum):
    NOT_NEEDED = "not_needed"      # already English
    PENDING = "pending"
    DONE = "done"
    FAILED = "failed"


class Language(StrEnum):
    ENGLISH = "en"
    URDU = "ur"
    UNKNOWN = "unknown"


class MatchReason(StrEnum):
    """Why an article was shown to a user. Explains the alert in the UI.

    INDUSTRY and DEPENDENCY are what stop two businesses that happen to follow
    the same topics receiving identical feeds. A cement price move is a
    *dependency* match for a builder and nothing at all for a software house,
    even though both may have ticked "commodity prices".
    """

    TOPIC = "topic"
    COMPANY = "company"
    CITY = "city"
    INDUSTRY = "industry"        # the article is about this reader's sector
    DEPENDENCY = "dependency"    # it names something this reader buys
    KEYWORD = "keyword"          # it matches a term they asked us to watch
    SAVED_SEARCH = "saved_search"


class NotificationChannel(StrEnum):
    """Delivery routes. WhatsApp is listed so the interface is shaped for it;
    it is not implemented and is rejected at send time until it is."""

    EMAIL = "email"
    WHATSAPP = "whatsapp"


class NotificationKind(StrEnum):
    IMMEDIATE = "immediate"   # one high-urgency article, sent at once
    DIGEST = "digest"         # the daily roundup
    WEEKLY = "weekly"


class DeliveryStatus(StrEnum):
    QUEUED = "queued"
    SENT = "sent"
    FAILED = "failed"
    SUPPRESSED = "suppressed"  # deliberately not sent (unsubscribed, duplicate)


class Confidence(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class BusinessType(StrEnum):
    """What kind of business this is, in the owner's own terms.

    Separate from BusinessSize, which counts people. A two-person startup and a
    two-person family trading firm are the same size and want different things:
    the first wants funding, regulation and competitor moves, the second wants
    the price of what it buys. Asking costs one tap and changes what we lead
    with.
    """

    STARTUP = "startup"
    SMALL = "small_business"
    MEDIUM = "medium_business"
    OTHER = "other"


class BusinessSize(StrEnum):
    MICRO = "micro"            # under 10 people
    SMALL = "small"            # 10-49
    MEDIUM = "medium"          # 50-249
    LARGE = "large"            # 250+


class RevenueRange(StrEnum):
    """Monthly revenue in Pakistani rupees. Ranges, because people will not
    type an exact figure and the estimator only needs an order of magnitude."""

    UNDER_1M = "under_1m"
    R1M_5M = "1m_5m"
    R5M_25M = "5m_25m"
    R25M_100M = "25m_100m"
    OVER_100M = "over_100m"
    UNDISCLOSED = "undisclosed"


class CompanyVerification(StrEnum):
    """What the weekly check of a watched company's website last found.

    See app/competitors/verification.py. UNCHECKED is the state before the
    first check and for a company with no website; none of these changes
    whether the company is watched.
    """

    UNCHECKED = "unchecked"
    OK = "ok"                      # answers, and names the company
    MOVED = "moved"                # answers from a different host
    UNREACHABLE = "unreachable"    # did not answer
    NAME_MISSING = "name_missing"  # answers, but no longer names the company


class CompanyRelationship(StrEnum):
    """What a watched company is to this business.

    A competitor, a customer and a supplier all deserve watching and none of
    them deserves the same treatment: a competitor winning a contract is a
    threat, a customer winning one is a prospect, and a supplier winning one
    may be a delivery slipping. Stored so the interface can say which.
    """

    COMPETITOR = "competitor"
    CUSTOMER = "customer"
    SUPPLIER = "supplier"
    OTHER = "other"


class CompetitorScale(StrEnum):
    """Whether a company is one this business actually competes against.

    A separate axis from CompetitorType, and the one that was missing. A
    six-van courier in three cities and Pakistan Post are both in logistics;
    only one of them is a company that business wins or loses work against.
    Classing the national carrier as "direct" was true and useless -- the
    type says *how* they compete, and says nothing about whether the reader
    is in the same fight.

    PEER is who they are actually up against. MAJOR is a market leader worth
    knowing about -- their pricing moves set the ceiling, their service
    failures are somebody's opportunity -- but not a company a reader of this
    size is bidding against, and shown apart so it cannot crowd out the list
    that matters.
    """

    PEER = "peer"            # roughly their size, overlapping ground
    MAJOR = "major"          # a market leader; context, not a rival
    UNKNOWN = "unknown"      # not classified, including everything stored
                             # before this distinction existed


class CompetitorType(StrEnum):
    """How a company competes with this business.

    The brief asks for the four to be distinguished, and they call for
    different reactions: a direct competitor winning a contract is a loss, a
    substitute gaining ground is a market shifting under you, and an emerging
    entrant is a thing to watch rather than answer.
    """

    DIRECT = "direct"            # same product, same market, same customer
    INDIRECT = "indirect"        # adjacent product, overlapping customer
    EMERGING = "emerging"        # new entrant, not yet at scale
    SUBSTITUTE = "substitute"    # a different answer to the same need
    UNKNOWN = "unknown"


class EvidenceLevel(StrEnum):
    """What stands behind a proposed competitor.

    The distinction the brief insists on: *Groq is the analysis engine, not
    the source of truth.* OBSERVED means we have seen this company named in an
    article we collected, and we can show the reader that article. UNVERIFIED
    means the model proposed the name from its own knowledge and we have no
    record of it -- which is allowed, and is labelled, and is sorted below
    everything we can evidence.
    """

    OBSERVED = "observed"        # named in an article we hold; we can cite it
    UNVERIFIED = "unverified"    # proposed by the model; no record of our own
    #: Found by a web search and then checked: the company's own homepage was
    #: fetched and names it, and `evidence_url` is the page that did. Our
    #: own record, not the search's; see app/competitors/search.py.
    VERIFIED = "verified"


class WatchStatus(StrEnum):
    """Whether this company is actually being watched, and who put it there.

    SUGGESTED is the important one. A name the model proposed is not a
    competitor; it is a question we are asking the user. It never counts
    towards a watchlist, never matches an article, and never appears anywhere
    that would read as a claim -- until a person confirms it.
    """

    SUGGESTED = "suggested"   # the model proposed it; nobody has agreed yet
    CONFIRMED = "confirmed"   # a person said yes, or added it themselves
    REJECTED = "rejected"     # a person said no. Kept, so we stop asking.


class DevelopmentKind(StrEnum):
    """What a company was reported to have done.

    Every one of these carries the sentence it was read from, out of an
    article or out of a post the company published itself. There is no
    category here for "we inferred it".

    One vocabulary for both sources, deliberately. A competitor opening a
    branch is the same kind of fact whether a newspaper reported it or the
    company announced it on its own channel, and two enums would mean two
    filters, two legends and two sets of labels for one idea.

    The last two arrived with the social work and are the two a company says
    about itself that a newspaper rarely prints.
    """

    PROJECT = "project"             # a new project, contract or tender won
    EXPANSION = "expansion"         # new plant, branch, market, capacity
    PRODUCT = "product"             # a new or withdrawn product or service
    PRICING = "pricing"             # a stated price or price change
    HIRING = "hiring"               # recruitment, layoffs, key appointments
    PARTNERSHIP = "partnership"     # a deal, joint venture or acquisition
    FINANCIAL = "financial"         # results, funding, listing
    REGULATORY = "regulatory"       # a ruling, penalty or licence
    CAMPAIGN = "campaign"           # a marketing push, promotion or offer
    POSITIONING = "positioning"     # a stated change in who they are for
    OTHER = "other"


class Verification(StrEnum):
    """How much weight a stored claim carries.

    The distinction the brief insists on and the one this product lives by. A
    REPORTED claim has a sentence from a named publication behind it. An
    ASSESSED one is the model's reading of that sentence and is labelled as
    such wherever it is shown. Nothing is stored that is neither.
    """

    REPORTED = "reported"   # an article said it; we hold the sentence
    ASSESSED = "assessed"   # the model's judgement about reported material


class IncidentKind(StrEnum):
    """What broke. Each one has a detector in Phase 9."""

    SOURCE_DOWN = "source_down"
    GROQ_FAILING = "groq_failing"
    QUEUE_BACKLOG = "queue_backlog"
    WORKER_SILENT = "worker_silent"
    EMAIL_FAILING = "email_failing"
    DATABASE_ERROR = "database_error"


class Severity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class PipelineStage(StrEnum):
    """The stages counted on the admin pipeline monitor."""

    COLLECTED = "collected"
    DEDUPED = "deduped"
    PREFILTERED_OUT = "prefiltered_out"
    EXTRACTED = "extracted"
    ANALYSED = "analysed"
    ANALYSIS_FAILED = "analysis_failed"
    RELEVANT = "relevant"
    MATCHED = "matched"
    ALERTED = "alerted"


class LlmPurpose(StrEnum):
    """Why we called Groq. Lets the admin portal split cost by use."""

    ANALYSIS = "analysis"
    TRANSLATION = "translation"
    HEALTH_CHECK = "health_check"   # the 'Test Groq now' button


class SocialPlatform(StrEnum):
    """The five the brief names.

    A fixed list on purpose. Each needs its own URL shapes and its own
    answer to what may lawfully be collected from it, and both live in
    `app/social/platforms.py`. Adding a sixth means a deliberate change to
    that table and a migration to widen this vocabulary, which is the right
    amount of friction for a decision with a legal dimension.
    """

    FACEBOOK = "facebook"
    INSTAGRAM = "instagram"
    LINKEDIN = "linkedin"
    X = "x"
    YOUTUBE = "youtube"


class SocialVerification(StrEnum):
    """How we know a page belongs to the company it is attached to.

    The distinction `EvidenceLevel` draws for competitors, applied to
    accounts and for the same reason: attaching the wrong Facebook page to a
    company puts a stranger's posts in somebody's competitor report, and a
    confident wrong answer is worse than none at all.

    DECLARED is the only state this engine produces today. It means the
    company's own website links to the page -- the company saying in public
    that the account is theirs. Nothing we could infer comes close, so
    nothing else is treated as verified.
    """

    DECLARED = "declared"        # linked from the company's own website
    UNVERIFIED = "unverified"    # recorded, but nobody has shown it is theirs
    REJECTED = "rejected"        # a person said it is not. Kept, so we stop asking.

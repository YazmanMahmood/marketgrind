"""Proposing companies a business might want to watch.

This is the one service in the system that asks the model for names it has not
been given, and that makes it the one with the sharpest tension in the brief:
*"Groq should suggest potential competitors"* sits beside *"Do not invent
competitors."*

The resolution is structural, not a matter of prompt wording.

**A suggestion is a question, not a claim.** Every name returned here is
stored with `status = SUGGESTED`. In that state it is not counted in a
watchlist, never matched against an article, never appears in a competitor
comparison, and never produces a development. It exists in exactly one place:
a list headed "are these your competitors?", each with the model's reason
beside it, each with Confirm and Dismiss. Nothing happens until a person
answers.

**Nothing is asserted about them.** The model is asked for a name, a sector
and a one-line reason for proposing it. It is not asked for revenue, market
share, headcount, pricing or recent activity, because it has no evidence for
any of those and a field invites an answer. Everything this product later
shows about a confirmed company comes from an article with a sentence
attached.

**A rejection is remembered.** A dismissed name is kept with
`status = REJECTED` so it is never proposed again. Asking twice is how a
feature teaches people to ignore it.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.charter import system_prompt
from app.analysis.groq_client import GroqClient, GroqNotConfigured
from app.business.industries import industry_by_slug
from app.competitors import candidates
from app.logging import get_logger
from app.models.enums import (
    CompanyVerification,
    BusinessSize,
    CompanyRelationship,
    CompetitorScale,
    CompetitorType,
    EvidenceLevel,
    LlmPurpose,
    WatchStatus,
)
from app.models.user import TrackedCompany, User
from app.sources.normalize import normalize_company

log = get_logger("competitors")

#: How many names to ask for. Enough to be useful, few enough that a person
#: will actually read them all before deciding.
WANTED = 6

#: How many of the suggestions should be companies the reader actually
#: competes with. The first account driven through onboarding -- a mill
#: with under 250 people in Faisalabad -- was handed Nishat, Gul Ahmed and
#: Sapphire: three market leaders and one peer, however clearly the prompt
#: asked for the opposite. The model's recall of famous names is better
#: than its recall of local ones, so when the first answer is short of
#: peers it is asked a second time for peers alone.
MIN_PEERS = 3
#: And market leaders are capped, so they cannot crowd the list whatever
#: the model returns.
MAX_MAJORS = 2

#: Below this assessed overlap a candidate is not offered at all.
#:
#: Industry labels are stored per *article*, not per company, so a market wrap
#: naming eight firms tags all eight with every sector the piece touches. A
#: PSX round-up mentioning cement and banking in one breath put Meezan Bank
#: and UBL in front of a precast concrete maker. The model saw through it --
#: it rated them 0.5 and called them indirect, against 0.9 for Fauji Cement --
#: so the fix is to trust that rating rather than to show everything it was
#: handed.
#:
#: This does not repair the underlying labelling, which needs company-level
#: sector data we do not hold. It keeps the weakness off the page.
MIN_CONFIDENCE = 0.6

#: A suggestion carries no evidence, so the token budget is small. A reasoning
#: model still needs room to think before it answers -- see the health check.
MAX_TOKENS = 1200

#: The task when we have candidates of our own. This is the normal path: the
#: model classifies and ranks companies our articles have actually named,
#: which is analysis rather than recall.
CLASSIFY_TASK = """Your task: judge which of the listed companies the business below should watch, and how each competes with it.

The list is companies our own collected articles have named. It is evidence; your knowledge of these companies is not.

Rules for this task specifically:
- Choose only from the numbered list. Do not add names.
- "index" is the number from the list. Return nothing you cannot number.
- "type" is how they compete: direct (same product, same market), indirect (adjacent product, overlapping customer), emerging (new entrant, not yet at scale) or substitute (a different answer to the same need).
- "relationship" is what they are to this business: competitor, customer or supplier. A company can be a supplier and still be worth watching.
- "confidence" is 0 to 1: how well they overlap on sector, product, geography and customer. It is not a probability that the company exists.
- "reason" is one short sentence resting on the sector and the headline shown. Never a claim about their size, revenue, market share or recent activity.
- Leave out anything plainly irrelevant. A short list is a correct answer.

Return JSON exactly:
{"matches": [{"index": 1, "type": "direct|indirect|emerging|substitute", "relationship": "competitor|customer|supplier", "confidence": 0.0, "reason": "..."}]}"""

#: The fallback, used only when the register holds nothing for this sector.
#: What comes back is stored UNVERIFIED and labelled as such on the page,
#: because we have no record of our own that these companies exist.
PROPOSE_TASK = """Your task: name companies operating in Pakistan that the business below may want to watch.

We have no collected articles for this sector yet, so there is no evidence to work from and you are being asked for recall. Treat that as a reason for caution rather than licence.

Rules for this task specifically:
- Name only companies you are confident actually exist and operate in Pakistan. A plausible-sounding name is worse than a short list.
- Every suggestion carries a "scale", and this is the field that decides whether the answer is useful.
    "peer"  = a company this business realistically wins or loses work against: roughly its size, operating in the cities listed above, chasing the same customers. This is the list that matters.
    "major" = a market leader. Worth knowing about, because their pricing sets the ceiling and their service failures are somebody's opportunity -- but not a company a business this size is bidding against.
- Read the size and the cities above before deciding either. A six-van courier working three cities does not compete with the national carriers, however true it is that both move parcels. Everything the business told us about how it operates -- fleet, routes, who it sells to -- is there to be used.
- Return at most three "major" names, and only ones that genuinely shape this market. Listing the famous companies in the sector is a failure even though every name is correct: the reader already knows them, cannot act on them, and learns nothing from being told.
- "peer" names are the point of the task. Regional and city-level operators, franchise networks, and specialists in their lanes. If you know few by name, return few -- a short list of companies they actually compete with beats a long list of companies they do not.
- A business that is itself large has large peers. Do not force small names onto a company with 250+ people.
- Say nothing about their size, revenue, market share, pricing, customers or recent activity. You have no evidence for any of it and must not guess.
- "reason" is one short sentence resting only on sector and location.
- "website" is the company's own homepage if you are confident of it, and "" if you are not. A guessed domain is worse than none: we fetch it, and a wrong one wastes a request and teaches us nothing. Never invent a plausible-looking domain.
- If you cannot name real companies for this sector, return an empty list. An empty list is correct, and better than a guess.

Return JSON exactly:
{"suggestions": [{"name": "...", "sector": "...", "type": "direct|indirect|emerging|substitute", "scale": "peer|major", "relationship": "competitor|customer|supplier", "reason": "...", "website": "..."}]}"""


#: The ask for companies the reader typed. They arrive as bare names, and the
#: page then shows "Not classified" beside every one: the reader knows who
#: they are, and the product looks as if it does not. Nothing is chosen or
#: dropped here; every name gets a description.
NAMED_TASK = """Your task: describe the companies the business below has told us it watches, so the page can say what each is to them.

These names were typed by the reader. Every one of them is real to the reader. Describe every one; do not drop any and do not add any.

Rules for this task specifically:
- "index" is the number from the list. Return every index exactly once.
- "scale" is whether the reader is in the same fight:
    "peer"  = roughly this business's size, competing for the same work in the same cities.
    "major" = a market leader, national brand or listed group that sets the prices others bid under.
  Read the size and the cities above before deciding. A listed group is always "major".
- "type" is how they compete: direct (same product, same market), indirect (adjacent product, overlapping customer), emerging (new entrant, not yet at scale), substitute (a different answer to the same need), or "unknown" if the name and sector do not tell you.
- "sector" is two or three words for what the company does, or "" if you do not know.
- Say nothing about revenue, market share, pricing or recent activity. You have no evidence for any of it.

Return JSON exactly:
{"matches": [{"index": 1, "scale": "peer|major", "type": "direct|indirect|emerging|substitute|unknown", "sector": "..."}]}"""

#: The second ask, when the first came back short of peers. Nothing about
#: market leaders is wanted here; the reader already knows them.
PEERS_TASK = """Your task: name companies in Pakistan of about the same size as the business below, in the same cities, that it would realistically win or lose work against.

We have no collected articles for this sector, so you are being asked for recall. Treat that as a reason for caution rather than licence.

Rules for this task specifically:
- Peers only. Do NOT name market leaders, national brands or listed groups: the reader knows them and cannot act on them. Every name here carries scale "peer".
- Read the size and the cities before answering. A business with under 50 people competes with other small operators in its own city, not with the companies whose adverts it sees.
- Regional and city-level operators, family firms, specialists in the same lane, and the mid-sized names in the same industrial area are what is wanted. The sub-industry and the products the business describes are the best clue to who its rivals are.
- Name only companies you are confident actually exist. If you know few by name, return few; if none, return an empty list. An empty list is correct and better than a guess.
- Say nothing about their size, revenue, market share, pricing, customers or recent activity. "reason" is one short sentence resting only on sector and location.
- "website" is the company's own homepage if you are confident of it, and "" if you are not. Never invent a plausible-looking domain.

Return JSON exactly:
{"suggestions": [{"name": "...", "sector": "...", "type": "direct|indirect|emerging|substitute", "scale": "peer", "relationship": "competitor|customer|supplier", "reason": "...", "website": "..."}]}"""

#: The homepage of companies the reader named. A typed name has no
#: website, and without one nothing downstream -- notices, the press
#: feed, social accounts -- has anywhere to read. Asked for, then fetched
#: before it is believed.
WEBSITES_TASK = """Your task: give the official homepage of each Pakistani company named below, where you are confident of it.

Rules:
- Only the company's own site, and only when you are confident. A guessed or plausible-looking domain is worse than none: we fetch it, and a wrong one teaches us nothing. Leave "website" as "" when unsure.
- Match each name exactly as given.

Return JSON exactly:
{"sites": [{"name": "...", "website": "..."}]}"""


@dataclass
class Suggestion:
    """One proposed company, before anybody has agreed to it.

    `evidence_level` is the field that matters. OBSERVED means this company
    was named in an article we collected and `article_id` points at it, so a
    reader can open the source and judge for themselves. UNVERIFIED means the
    model produced the name from its own knowledge and we hold no record of
    it -- permitted, labelled, and sorted last.
    """

    name: str
    sector: str = ""
    relationship: CompanyRelationship = CompanyRelationship.COMPETITOR
    competitor_type: CompetitorType = CompetitorType.UNKNOWN
    reason: str = ""
    #: Whether this is somebody they actually compete with, or a market
    #: leader shown for context. UNKNOWN only where the model did not say.
    scale: CompetitorScale = CompetitorScale.UNKNOWN
    #: Their own homepage, when the model was confident of one.
    #:
    #: Not a claim and not shown as one -- it is a lead. Everything that
    #: reads it checks it first: newsroom collection fetches the site and
    #: registers a press feed only if one is there, and social discovery
    #: records an account only where the site itself links it. A wrong domain
    #: therefore produces nothing rather than something false, which is why
    #: asking a model for one is safe here and would not be for a figure.
    #:
    #: Without it both of those are dead ends, which is what made a freshly
    #: confirmed watchlist show "no website for them" six times over.
    website: str = ""
    confidence: float | None = None
    evidence_level: EvidenceLevel = EvidenceLevel.UNVERIFIED
    article_id: int | None = None
    article_title: str = ""
    article_url: str = ""
    source_name: str = ""
    location: str = ""

    @property
    def is_evidenced(self) -> bool:
        """Something of ours stands behind the name: an article we hold, or
        a homepage we fetched that says it."""
        return self.evidence_level in (EvidenceLevel.OBSERVED, EvidenceLevel.VERIFIED)


def _profile_brief(user: User) -> str:
    """What the model is told about the business. Deliberately small.

    Only the fields that bear on who a competitor might be. Revenue, cost mix
    and borrowings are none of this service's business and are not sent: the
    context assembly layer supplies what a task needs and nothing else, which
    is both a privacy position and a cheaper request.
    """
    profile = user.profile
    if profile is None:
        return "No business profile has been filled in."

    industry = industry_by_slug(profile.industry)
    lines = [
        f"Industry: {industry.label}",
        f"Based in: {profile.primary_city or 'not stated'}",
    ]

    # Size, in headcount rather than as a label. "small" means little to a
    # model deciding who a business competes with; "10-49 people" does.
    #
    # It was missing, and its absence was the whole problem: asked to name
    # logistics companies in Pakistan with no sense of scale, the only
    # correct answer is the national carriers. A six-van courier was handed
    # TCS, DHL and Pakistan Post -- all true, none of them anybody they can
    # act on, and all of them names they already knew.
    if profile.size:
        lines.append(f"Size: {SIZE_IN_PEOPLE.get(profile.size, profile.size.value)}")
    if profile.employee_count:
        lines.append(f"Employees: {profile.employee_count}")

    # Where they actually work, not just where they are registered.
    cities = _cities_served(user)
    if cities:
        lines.append(f"Operates in: {', '.join(cities)}")

    if profile.business_type:
        lines.append(f"Type: {profile.business_type.value.replace('_', ' ')}")
    if profile.description:
        lines.append(f"What they do: {profile.description[:400]}")
    if profile.main_products:
        lines.append(f"What they sell: {profile.main_products[:300]}")
    if profile.main_materials:
        lines.append(f"What they buy: {profile.main_materials[:300]}")

    # Everything else they answered, including the questions this industry
    # asks and no other does. For a haulier that is fleet size, vehicle types
    # and routes -- which is most of the answer to who they compete with:
    # three vans running Lahore to Islamabad and two hundred prime movers
    # running nationwide are not in the same market, whatever the sector
    # label says. It was collected at onboarding and never sent.
    for key, value in (profile.operations or {}).items():
        text = str(value).strip()
        if not text:
            continue
        label = key.replace("ops_", "").replace("_", " ").capitalize()
        lines.append(f"{label}: {text[:200]}")
    return "\n".join(lines)


#: Headcount rather than a label, because the label is what a model has to
#: guess at and the headcount is what decides who somebody competes with.
SIZE_IN_PEOPLE = {
    BusinessSize.MICRO: "micro, under 10 people",
    BusinessSize.SMALL: "small, 10-49 people",
    BusinessSize.MEDIUM: "medium, 50-249 people",
    BusinessSize.LARGE: "large, 250+ people",
}


def _cities_served(user: User) -> list[str]:
    """The cities this business told us it works in, its own first.

    Off the relationship rather than a query: `_profile_brief` is handed a
    user and no session, and giving it one so it could re-fetch rows already
    loaded would be a worse trade than it looks.
    """
    profile = user.profile
    chosen = [
        row.city.strip()
        for row in (user.cities or [])
        if row.city and row.city.strip()
    ]
    home = (profile.primary_city or "").strip() if profile else ""
    ordered = ([home] if home else []) + [c for c in chosen if c.lower() != home.lower()]
    # Title case: one form gives back "LAHORE" and "islamabad" from the same
    # reader, and neither is how anybody writes a city.
    return [city.title() for city in ordered][:8]


def _known_names(db: Session, user: User) -> set[str]:
    """Everything already on this user's list, in any state.

    Including rejections. A name somebody has already dismissed must not come
    back round, and a name they already watch is not a suggestion.
    """
    return {
        row.normalized_name
        for row in db.scalars(
            select(TrackedCompany).where(TrackedCompany.user_id == user.id)
        )
    }


def parse(payload: dict | None) -> list[Suggestion]:
    """Validate the model's reply into suggestions, dropping anything odd.

    Separated from the call so it can be tested against a recorded reply, and
    so a malformed response produces an empty list rather than an exception on
    somebody's onboarding page.
    """
    if not isinstance(payload, dict):
        return []

    out: list[Suggestion] = []
    for raw in payload.get("suggestions") or []:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or "").strip()
        # A name that is one word of fewer than three letters, or that reads
        # like a placeholder, is the model filling a field rather than
        # answering.
        if len(name) < 3 or len(name) > 200:
            continue
        if name.lower() in {"n/a", "none", "unknown", "example", "company"}:
            continue

        try:
            relationship = CompanyRelationship(
                str(raw.get("relationship") or "competitor").strip().lower()
            )
        except ValueError:
            relationship = CompanyRelationship.COMPETITOR

        try:
            competitor_type = CompetitorType(
                str(raw.get("type") or "unknown").strip().lower()
            )
        except ValueError:
            competitor_type = CompetitorType.UNKNOWN

        out.append(
            Suggestion(
                name=name,
                sector=str(raw.get("sector") or "").strip()[:120],
                relationship=relationship,
                competitor_type=competitor_type,
                reason=str(raw.get("reason") or "").strip()[:300],
                scale=_scale_of(raw.get("scale")),
                # A lead, not a claim: everything that reads it fetches it
                # first, so a wrong one costs a request and nothing else.
                website=str(raw.get("website") or "").strip()[:300],
                # Nothing of ours stands behind this name. Said plainly here
                # so the interface can say it plainly to the reader.
                evidence_level=EvidenceLevel.UNVERIFIED,
            )
        )
    return out


def parse_matches(payload: dict | None, pool: list) -> list[Suggestion]:
    """Validate the classifier's reply against the list it was given.

    An index outside the list is dropped. That is the guarantee this path
    rests on: the model answers with numbers, so a company it invented has no
    number and cannot reach a user. Nothing here trusts a name the model
    typed, because it was never asked to type one.
    """
    if not isinstance(payload, dict):
        return []

    out: list[Suggestion] = []
    seen: set[int] = set()

    for raw in payload.get("matches") or []:
        if not isinstance(raw, dict):
            continue
        try:
            index = int(raw.get("index"))
        except (TypeError, ValueError):
            continue
        if index < 1 or index > len(pool) or index in seen:
            continue
        seen.add(index)
        candidate = pool[index - 1]

        try:
            competitor_type = CompetitorType(str(raw.get("type") or "unknown").strip().lower())
        except ValueError:
            competitor_type = CompetitorType.UNKNOWN
        try:
            relationship = CompanyRelationship(
                str(raw.get("relationship") or "competitor").strip().lower()
            )
        except ValueError:
            relationship = CompanyRelationship.COMPETITOR

        try:
            confidence = float(raw.get("confidence"))
        except (TypeError, ValueError):
            confidence = None
        if confidence is not None:
            confidence = max(0.0, min(1.0, confidence))

        out.append(
            Suggestion(
                name=candidate.name,
                sector=", ".join(sorted(candidate.industries)[:2]),
                relationship=relationship,
                competitor_type=competitor_type,
                reason=str(raw.get("reason") or "").strip()[:300],
                confidence=confidence,
                # The company came from our own articles, so we can cite one.
                evidence_level=EvidenceLevel.OBSERVED,
                article_id=candidate.article_id,
                article_title=candidate.article_title,
                article_url=candidate.article_url,
                source_name=candidate.source_name,
            )
        )
    return out


def classify(
    db: Session, user: User, pool: list, client: GroqClient | None = None
) -> list[Suggestion]:
    """Ask which of the companies we have seen are worth watching, and how.

    The model chooses from a numbered list and returns indices. A name it
    invents has no index and is therefore impossible to return, which is a
    stronger guarantee than asking it not to invent one.

    Routed through `app.analysis.llm`, which sends this to Gemini where one is
    configured. Deciding whether a company that appeared in the same article
    is a rival, a supplier or merely adjacent is the judgement this feature
    stands on, and getting it wrong puts a stranger on somebody's watchlist.
    """
    from app.analysis import llm

    system = system_prompt(CLASSIFY_TASK)
    prompt = (
        f"The business:\n\n{_profile_brief(user)}\n\n"
        f"Companies our articles have named:\n{candidates.describe(pool)}\n\n"
        f"Choose at most {WANTED}."
    )
    def ask():
        if client is not None:
            answer = client.complete(
                system=system, user=prompt,
                purpose=LlmPurpose.ANALYSIS, max_tokens=MAX_TOKENS,
            )
        else:
            answer = llm.complete(
                "competitor_classification",
                country=llm.country_of(user),
                system=system, user=prompt,
                purpose=LlmPurpose.ANALYSIS, max_tokens=MAX_TOKENS,
            )
        db.add_all(answer.log_rows())
        if not answer.ok:
            log.warning(
                "competitor classification failed",
                extra={"user_id": user.id, "detail": (answer.error or "")[:200]},
            )
        return answer

    # Keyed on the whole prompt, which carries both the profile and the
    # candidate list. Either changing is a different question and gets asked
    # again; neither changing means a reader who opens the competitor page
    # twice is not charged for two opinions -- which would also be two
    # slightly different ones, and read as the product changing its mind.
    if client is not None:
        result = ask()
        data = result.data if result.ok else None
    else:
        data = llm.cached(
            db, user.id, "competitor_classification",
            llm.prompt_key("competitor_classification", prompt),
            ask,
        )
    return parse_matches(data, pool) if data else []


def propose(db: Session, user: User, client: GroqClient | None = None) -> list[Suggestion]:
    """Ask for names from the model's own knowledge. The fallback only.

    Used when the register holds nothing for this sector. Everything returned
    is UNVERIFIED, because we have no record of our own that these companies
    exist, and the interface says so.
    """
    from app.analysis import llm

    brief = _profile_brief(user)
    prompt = f"The business:\n\n{brief}\n\nName up to {WANTED} companies."

    def ask():
        if client is not None:
            answer = client.complete(
                system=system_prompt(PROPOSE_TASK),
                user=prompt,
                purpose=LlmPurpose.ANALYSIS,
                max_tokens=MAX_TOKENS,
            )
        else:
            answer = llm.complete(
                "competitor_discovery",
                country=llm.country_of(user),
                system=system_prompt(PROPOSE_TASK),
                user=prompt,
                purpose=LlmPurpose.ANALYSIS,
                max_tokens=MAX_TOKENS,
            )
        db.add_all(answer.log_rows())
        if not answer.ok:
            log.warning(
                "competitor proposal failed",
                extra={"user_id": user.id, "detail": (answer.error or "")[:200]},
            )
        return answer

    # An explicit client means a caller wanted that provider -- a test with
    # a stub, or the admin portal checking one. Serving it a cached answer
    # from a different provider would defeat the point, so it is skipped.
    if client is not None:
        result = ask()
        data = result.data if result.ok else None
    else:
        data = llm.cached(
            db, user.id, "competitor_discovery",
            llm.prompt_key("competitor_discovery", "propose", brief),
            ask,
        )
    known = _known_names(db, user)
    found = [
        item for item in parse(data or {})
        if normalize_company(item.name) not in known
    ]

    # Short of peers: ask again for peers alone. The first answer is kept;
    # this one fills the list from the side the reader can act on.
    peers = [item for item in found if item.scale is CompetitorScale.PEER]
    if len(peers) < MIN_PEERS:
        more = _propose_peers(db, user, brief, client)
        seen = {normalize_company(item.name) for item in found} | known
        for item in more:
            key = normalize_company(item.name)
            if key and key not in seen:
                seen.add(key)
                found.append(item)

    return rank_tiers(found)[:WANTED]


def rank_tiers(found: list[Suggestion]) -> list[Suggestion]:
    """Peers first, market leaders capped and last, unknowns between.

    The order a reader meets them in is part of the answer: a list that
    opens with three national brands reads as "we do not know who you
    compete with", whatever follows.
    """
    peers = [item for item in found if item.scale is CompetitorScale.PEER]
    majors = [item for item in found if item.scale is CompetitorScale.MAJOR][:MAX_MAJORS]
    others = [
        item for item in found
        if item.scale not in (CompetitorScale.PEER, CompetitorScale.MAJOR)
    ]
    return peers + others + majors


def _propose_peers(
    db: Session, user: User, brief: str, client: GroqClient | None
) -> list[Suggestion]:
    from app.analysis import llm

    prompt = f"The business:\n\n{brief}\n\nName up to {WANTED} peer companies."

    def ask():
        if client is not None:
            answer = client.complete(
                system=system_prompt(PEERS_TASK), user=prompt,
                purpose=LlmPurpose.ANALYSIS, max_tokens=MAX_TOKENS,
            )
        else:
            answer = llm.complete(
                "competitor_discovery", system=system_prompt(PEERS_TASK), user=prompt,
                purpose=LlmPurpose.ANALYSIS, max_tokens=MAX_TOKENS,
                country=llm.country_of(user),
            )
        db.add_all(answer.log_rows())
        if not answer.ok:
            log.warning(
                "peer proposal failed",
                extra={"user_id": user.id, "detail": (answer.error or "")[:200]},
            )
        return answer

    if client is not None:
        result = ask()
        data = result.data if result.ok else None
    else:
        data = llm.cached(
            db, user.id, "competitor_discovery",
            llm.prompt_key("competitor_discovery", "peers", brief),
            ask,
        )
    items = parse(data or {})
    for item in items:
        # Whatever the model wrote in the field, this ask was for peers.
        item.scale = CompetitorScale.PEER
    return items


def suggest(db: Session, user: User, client: GroqClient | None = None) -> list[Suggestion]:
    """Candidates for this business, best-evidenced first.

    Our own register is tried first and is the normal path. The model is asked
    to recall names only when the register offers nothing for this sector.
    """
    pool = candidates.from_corpus(db, user)

    found: list[Suggestion] = []
    if pool:
        found = classify(db, user, pool, client)

    # The web, when a provider is configured: names chosen from search
    # results and proven against their own homepage. Added beside the
    # corpus candidates rather than instead of them, de-duplicated by
    # normalised name. See app/competitors/search.py.
    if len(found) < WANTED:
        from app.competitors import search as websearch_discovery

        outcome = websearch_discovery.discover(db, user, client=client)
        have = {normalize_company(item.name) for item in found}
        for item in outcome.verified:
            key = normalize_company(item.name)
            if key and key not in have:
                have.add(key)
                found.append(item)
        if outcome.limitation:
            log.info("search discovery limited", extra={"user_id": user.id, "detail": outcome.limitation})

    # The model's recall is the last resort, used only when neither our
    # corpus nor the web gave a single name. Everything it returns is
    # UNVERIFIED and labelled so, and never given a website.
    if not found:
        found = propose(db, user, client)

    # A candidate the model rated poorly is one it was handed by a weak
    # industry label rather than one it found. Dropping those is the
    # difference between a suggestion list and a list of companies that were
    # in the newspaper. Unrated candidates -- the fallback path returns none
    # -- are kept, because there is nothing to judge them by.
    found = [
        item
        for item in found
        if item.confidence is None or item.confidence >= MIN_CONFIDENCE
    ]

    # Evidenced first, then by assessed overlap. A reader working down the
    # list meets the ones we can show a source for before the ones we cannot.
    found.sort(key=lambda item: (not item.is_evidenced, -(item.confidence or 0)))
    return rank_tiers(found)[:WANTED]



def store(db: Session, user: User, suggestions: list[Suggestion]) -> int:
    """Write suggestions to the watchlist in the SUGGESTED state.

    They are questions at this point. `is_watched` is false for every one of
    them, so nothing else in the system will treat them as companies this user
    watches until somebody confirms.
    """
    known = _known_names(db, user)
    added = 0
    for suggestion in suggestions:
        key = normalize_company(suggestion.name)
        if not key or key in known:
            continue
        # A verified suggestion is one whose homepage we fetched and which
        # named the company; the page that proved it is the evidence URL.
        # Without that URL the label is a claim with nothing behind it, so
        # the row is not written at all.
        if suggestion.evidence_level == EvidenceLevel.VERIFIED and not suggestion.article_url:
            log.warning(
                "verified suggestion without evidence dropped",
                extra={"user_id": user.id, "company": suggestion.name[:80]},
            )
            continue
        known.add(key)
        db.add(
            TrackedCompany(
                user_id=user.id,
                name=suggestion.name[:200],
                normalized_name=key[:200],
                sector=suggestion.sector or None,
                # A website is stored only where something checked it: the
                # search path fetched it, the corpus path's lead is fetched
                # by whatever reads it. The model's recall never gets one;
                # a guessed domain under an unverified name would read as a
                # fact the product had established.
                website=(
                    _plausible_site(suggestion.website)
                    if suggestion.evidence_level != EvidenceLevel.UNVERIFIED
                    else None
                ),
                relationship_type=suggestion.relationship,
                competitor_type=suggestion.competitor_type,
                scale=suggestion.scale,
                status=WatchStatus.SUGGESTED,
                suggestion_note=suggestion.reason or None,
                # What stands behind the suggestion. An OBSERVED one carries
                # the article that named the company, so the reader can open
                # it; an UNVERIFIED one carries nothing and says so.
                evidence_level=suggestion.evidence_level,
                evidence_article_id=suggestion.article_id,
                evidence_url=suggestion.article_url or None,
                evidence_snippet=suggestion.article_title or None,
                confidence=suggestion.confidence,
                location=suggestion.location or None,
                enabled=True,
            )
        )
        added += 1
    if added:
        db.commit()
    log.info("competitor suggestions stored", extra={"user_id": user.id, "count": added})
    return added


def decide(db: Session, company: TrackedCompany, confirmed: bool) -> None:
    """Record a person's answer to a suggestion."""
    company.status = WatchStatus.CONFIRMED if confirmed else WatchStatus.REJECTED
    company.decided_at = dt.datetime.now(dt.UTC)
    db.commit()


def undo_dismissal(db: Session, company: TrackedCompany) -> bool:
    """Put a dismissed suggestion back as a suggestion, for the Undo button.

    Only a dismissal: undoing a confirmation would leave behind the matches
    it already made, so that is not offered. Returns whether anything changed.
    """
    if company.status is not WatchStatus.REJECTED:
        return False
    company.status = WatchStatus.SUGGESTED
    company.decided_at = None
    db.commit()
    return True


def set_website(db: Session, company: TrackedCompany, value: str | None) -> str | None:
    """Record the website a person gave for a company they watch.

    Shape is checked here (a host with a dot, a scheme added if missing);
    whether the page really names the company is the weekly check's job,
    so the verification state goes back to UNCHECKED and the next pass
    settles it. An empty value clears the website. Nonsense raises
    ValueError, which the route turns into a 422 the form can show.
    """
    text = (value or "").strip()
    if not text:
        site = None
    else:
        site = _plausible_site(text)
        if site is None:
            raise ValueError("That does not look like a website address.")
    company.website = site
    company.verification_status = CompanyVerification.UNCHECKED
    company.verification_note = None
    db.commit()
    return site


def pending(db: Session, user: User) -> list[TrackedCompany]:
    """Suggestions awaiting an answer, oldest first."""
    return list(
        db.scalars(
            select(TrackedCompany)
            .where(
                TrackedCompany.user_id == user.id,
                TrackedCompany.status == WatchStatus.SUGGESTED,
            )
            .order_by(TrackedCompany.id)
        )
    )


def refresh(db: Session, user: User) -> int:
    """Suggest and store in one step, for onboarding and the manual button.

    A missing API key is not an error here: competitor discovery is a help,
    not a dependency, and a deployment without a key should still let somebody
    finish signing up.
    """
    try:
        find_websites(db, user)
        classify_named(db, user)
        return store(db, user, suggest(db, user))
    except GroqNotConfigured:
        log.info("competitor discovery skipped: no API key")
        return 0


def classify_named(db: Session, user: User, client: GroqClient | None = None) -> int:
    """Say what the companies the reader typed are to them.

    A typed name arrives with no scale and no type, and the competitors page
    then shows "Not classified" beside it for ever. Two steps. By rule
    first: a company with a stock exchange symbol is listed, and a listed
    group is a market leader to any business signing up here, so it is
    "major" without a model call. Then one call per reader for the rest,
    cached on the names, so the same question is not paid for twice.
    Returns how many rows changed.
    """
    from app.analysis import llm

    rows = list(
        db.scalars(
            select(TrackedCompany).where(
                TrackedCompany.user_id == user.id,
                TrackedCompany.status == WatchStatus.CONFIRMED,
                TrackedCompany.enabled.is_(True),
                TrackedCompany.scale == CompetitorScale.UNKNOWN,
            ).order_by(TrackedCompany.id)
        )
    )
    if not rows:
        return 0

    changed = 0
    pending: list[TrackedCompany] = []
    for row in rows:
        if (row.psx_symbol or "").strip():
            row.scale = CompetitorScale.MAJOR
            changed += 1
        else:
            pending.append(row)

    if pending:
        listed = "\n".join(
            f"[{index}] {row.name}" + (f" — {row.sector}" if row.sector else "")
            for index, row in enumerate(pending, start=1)
        )
        system = system_prompt(NAMED_TASK)
        prompt = (
            f"The business:\n\n{_profile_brief(user)}\n\n"
            f"Companies the reader watches:\n{listed}\n\nDescribe every one."
        )

        def ask():
            if client is not None:
                answer = client.complete(
                    system=system, user=prompt,
                    purpose=LlmPurpose.ANALYSIS, max_tokens=MAX_TOKENS,
                )
            else:
                answer = llm.complete(
                    "competitor_named",
                    country=llm.country_of(user),
                    system=system, user=prompt,
                    purpose=LlmPurpose.ANALYSIS, max_tokens=MAX_TOKENS,
                )
            db.add_all(answer.log_rows())
            if not answer.ok:
                log.warning(
                    "named competitor classification failed",
                    extra={"user_id": user.id, "detail": (answer.error or "")[:200]},
                )
            return answer

        if client is not None:
            result = ask()
            data = result.data if result.ok else None
        else:
            data = llm.cached(
                db, user.id, "competitor_named",
                llm.prompt_key("competitor_named", prompt),
                ask,
            )

        seen: set[int] = set()
        matches = data.get("matches") if isinstance(data, dict) else None
        for raw in matches if isinstance(matches, list) else []:
            if not isinstance(raw, dict):
                continue
            try:
                index = int(raw.get("index"))
            except (TypeError, ValueError):
                continue
            if index < 1 or index > len(pending) or index in seen:
                continue
            seen.add(index)
            row = pending[index - 1]
            touched = False
            scale = _scale_of(raw.get("scale"))
            if scale is not CompetitorScale.UNKNOWN:
                row.scale = scale
                touched = True
            if row.competitor_type is CompetitorType.UNKNOWN:
                try:
                    kind = CompetitorType(str(raw.get("type") or "unknown").strip().lower())
                except ValueError:
                    kind = CompetitorType.UNKNOWN
                if kind is not CompetitorType.UNKNOWN:
                    row.competitor_type = kind
                    touched = True
            sector = str(raw.get("sector") or "").strip()
            if sector and not row.sector:
                row.sector = sector[:120]
                touched = True
            if touched:
                changed += 1

    if changed:
        db.commit()
        log.info("named competitors classified", extra={"user_id": user.id, "count": changed})
    return changed


def classify_named_all(db: Session, limit: int = 20) -> int:
    """The daily sweep: every reader with a typed company still unclassified.

    Bounded by readers, not rows, because the cost is one call per reader.
    A missing key classifies by rule alone and stops there.
    """
    user_ids = list(
        db.scalars(
            select(TrackedCompany.user_id)
            .where(
                TrackedCompany.status == WatchStatus.CONFIRMED,
                TrackedCompany.enabled.is_(True),
                TrackedCompany.scale == CompetitorScale.UNKNOWN,
            )
            .distinct()
            .limit(limit)
        )
    )
    changed = 0
    for user_id in user_ids:
        user = db.get(User, user_id)
        if user is None:
            continue
        try:
            changed += classify_named(db, user)
        except GroqNotConfigured:
            log.info("named competitor classification: no API key, rule only")
            break
        except Exception as exc:
            db.rollback()
            log.warning(
                "named competitor classification failed for one reader",
                extra={"user_id": user_id, "detail": f"{type(exc).__name__}: {exc}"[:200]},
            )
    return changed


def find_websites(db: Session, user: User, client: GroqClient | None = None) -> int:
    """Give the companies the reader named a homepage, if one can be found
    and fetched. Returns how many were filled in.

    A typed name arrives with no website, and the competitors page then
    says "we have no website for them" under every panel: no notices, no
    press feed, no social accounts, because every one of those starts from
    the company's own site. The model is asked for the homepage with the
    same rule as discovery -- only when confident -- and the answer is
    believed only once the page has been fetched and answers 200.
    """
    from app.analysis import llm

    rows = list(
        db.scalars(
            select(TrackedCompany).where(
                TrackedCompany.user_id == user.id,
                TrackedCompany.status == WatchStatus.CONFIRMED,
                TrackedCompany.website.is_(None),
            )
        )
    )
    if not rows:
        return 0

    names = sorted({row.name for row in rows})
    prompt = "The companies:\n" + "\n".join(f"- {name}" for name in names)

    def ask():
        if client is not None:
            answer = client.complete(
                system=system_prompt(WEBSITES_TASK), user=prompt,
                purpose=LlmPurpose.ANALYSIS, max_tokens=600,
            )
        else:
            answer = llm.complete(
                "competitor_discovery", system=system_prompt(WEBSITES_TASK), user=prompt,
                purpose=LlmPurpose.ANALYSIS, max_tokens=600,
                country=llm.country_of(user),
            )
        db.add_all(answer.log_rows())
        return answer

    if client is not None:
        result = ask()
        data = result.data if result.ok else None
    else:
        data = llm.cached(
            db, user.id, "competitor_discovery",
            llm.prompt_key("competitor_discovery", "websites", *names),
            ask,
        )
    offered = {}
    for raw in (data or {}).get("sites") or []:
        if isinstance(raw, dict):
            offered[normalize_company(str(raw.get("name") or ""))] = _plausible_site(raw.get("website"))

    filled = 0
    for row in rows:
        site = offered.get(row.normalized_name)
        # The page must name the company, not merely answer: a 200 proves
        # a site exists, which is not what is being claimed.
        if site and site_names(site, [row.name, *(alias.alias for alias in getattr(row, "aliases", []) or [])]):
            row.website = site
            filled += 1
    if filled:
        db.commit()
    log.info("websites found for named companies", extra={"user_id": user.id, "count": filled})
    return filled


def fill_missing_websites(db: Session, limit: int = 20) -> int:
    """Every reader whose confirmed companies still have no website, in turn.

    `find_websites` runs inside `refresh`, which onboarding starts the
    moment the industry is known -- one screen *before* the reader types
    the competitors and suppliers they already know of. So at the only
    time it ran, there was nothing to look up, and every typed name
    reached the competitors page as "we have no website for them" under
    all three of its panels. The worker calls this with the competitor
    pass, so a typed name gets its homepage within the hour without
    anybody pressing the suggest button. Bounded: the model answer is
    cached per set of names, so a company it cannot place is not asked
    about again until the cache expires.
    """
    user_ids = list(
        db.scalars(
            select(TrackedCompany.user_id)
            .where(
                TrackedCompany.status == WatchStatus.CONFIRMED,
                TrackedCompany.website.is_(None),
            )
            .distinct()
            .limit(limit)
        )
    )
    filled = 0
    for user_id in user_ids:
        user = db.get(User, user_id)
        if user is None or not user.is_active:
            continue
        try:
            filled += find_websites(db, user)
        except GroqNotConfigured:
            log.info("website lookup skipped: no API key")
            return filled
    return filled


def site_answers(url: str) -> bool:
    """Whether a homepage the model named actually answers.

    Fetched politely, like everything else. A 200 is the bar for existence;
    `site_names` is the bar for ownership, and is what the website lookup
    uses. Kept for callers that only need to know a site is up.
    """
    from app.sources.http import PoliteClient

    try:
        with PoliteClient() as web:
            result = web.get(url)
        return bool(getattr(result, "ok", False)) and getattr(result, "status", None) == 200
    except Exception:
        return False


def site_names(url: str, names: list[str]) -> bool:
    """Whether a homepage the model named is the company's: it answers,
    and its title or body carries the company's name or an alias.

    The same check the search path applies to its candidates
    (`app/competitors/search.py`). A model may be confident and wrong, and
    a page that exists but names somebody else must not be stored as a
    company's own.
    """
    from app.competitors.search import verify_homepage
    from app.sources.http import PoliteClient

    try:
        with PoliteClient() as web:
            return verify_homepage(web, url, [n for n in names if n]).ok
    except Exception:
        return False


def _plausible_site(value: str | None) -> str | None:
    """A homepage worth trying, or None.

    Shape only. Whether the domain is really theirs is settled by fetching
    it, which is what newsroom collection and social discovery already do --
    so the job here is to throw out what cannot be a URL at all rather than
    to pretend we can tell a real company site from a convincing guess.
    """
    text = (value or "").strip()
    if not text or " " in text:
        return None
    if not text.startswith(("http://", "https://")):
        text = f"https://{text}"
    host = text.split("//", 1)[-1].split("/", 1)[0]
    if "." not in host or host.startswith(".") or host.endswith("."):
        return None
    # The model names it and the worker fetches it, so the one check that
    # matters is that it does not point inside our own network. By literal
    # only: the fetch resolves the name and checks again.
    from app.sources.http import literal_host_problem

    if literal_host_problem(text):
        return None
    return text[:300]


def _scale_of(value) -> CompetitorScale:
    """Peer or major, or UNKNOWN when the model did not say.

    Unknown rather than a guess. Defaulting a missing answer to "peer" would
    quietly put market leaders back in the list this field exists to keep
    them out of, and defaulting to "major" would bury a real rival. Neither
    is better than admitting the model did not classify it.
    """
    text = str(value or "").strip().lower()
    if text == "peer":
        return CompetitorScale.PEER
    if text == "major":
        return CompetitorScale.MAJOR
    return CompetitorScale.UNKNOWN

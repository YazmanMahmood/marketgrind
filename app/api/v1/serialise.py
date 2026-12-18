"""Turning domain objects into the shapes the API returns.

Kept apart from the routes so that a route reads as "gather, serialise,
return" and so these can be tested without a request. Nothing here decides
anything: every judgement -- what is relevant, what something costs, why an
article reached a reader -- was already made by the code in `app/users/`,
`app/impact/` and `app/competitors/`, and is only being rendered here.
"""

from __future__ import annotations

from app.api.v1 import schemas
from app.countries import DEFAULT_CURRENCY, by_code
from app.business.industries import dependencies_for, industry_by_slug, label_for
from app.competitors import verification
from app.models.content import Article
from app.models.impact import ImpactEstimate
from app.models.user import CompanyDevelopment, TrackedCompany, User



def _link(value: str | None) -> str:
    """An outbound URL the browser may be handed, or an empty string.

    Article, post and profile addresses come from pages we fetched and from
    model output, and the frontend puts them straight into `href`. Only
    http and https ever reach it; a `javascript:` address becomes nothing
    and renders as plain text.
    """
    text = (value or "").strip()
    return text if text.lower().startswith(("http://", "https://")) else ""


def _link_or_none(value: str | None) -> str | None:
    return _link(value) or None


def _site_link(value: str | None) -> str:
    """An outbound URL, or a path inside this site: the evidence behind a
    competitive analysis points at `/feed/<id>` as often as at a paper."""
    text = (value or "").strip()
    if text.startswith("/") and not text.startswith("//"):
        return text
    return _link(text)

def _float(value) -> float | None:
    return None if value is None else float(value)


def business(user: User) -> schemas.BusinessOut | None:
    profile = user.profile
    if profile is None:
        return None

    dependencies = dependencies_for(profile)
    # The country's own record, so the client gets a display name and a
    # symbol without shipping the table to the browser. `by_code` falls back
    # to the default rather than raising: an unrecognised code should show
    # rupees, not break the page.
    from app.timezones import zone_name_for

    country = by_code(profile.country)
    return schemas.BusinessOut(
        industry=profile.industry,
        industry_label=label_for(profile.industry),
        business_type=profile.business_type.value if profile.business_type else None,
        country=country.code,
        country_name=country.name,
        currency=profile.currency or country.currency,
        currency_symbol=country.currency_symbol,
        locale=country.locale,
        date_order=country.date_order,
        timezone=zone_name_for(profile),
        markets=list(profile.market_codes),
        primary_city=profile.primary_city,
        description=profile.description,
        commodities=sorted(dependencies.commodities)[:30],
        has_cost_profile=bool(profile.cost_mix_total),
        onboarded=profile.onboarding_completed_at is not None,
    )


def me(user: User, csrf_token: str) -> schemas.MeOut:
    return schemas.MeOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        company_name=user.company_name,
        is_admin=user.is_admin,
        csrf_token=csrf_token,
        business=business(user),
        last_visit_at=_visit_line(user),
    )


def _visit_line(user):
    from app.users import visits

    return visits.since(user)


def source(article: Article) -> schemas.SourceOut | None:
    if article.source is None:
        return None
    from app.sources.tiers import tier_label

    return schemas.SourceOut(
        id=article.source.id,
        tier=article.source.tier,
        tier_label=tier_label(article.source.tier),
        country=article.source.country,
        last_success_at=article.source.last_success_at,
        name=article.source.name,
        domain=article.source.domain,
        credibility=article.source.credibility,
    )


def fact(row) -> schemas.FactOut:
    return schemas.FactOut(
        id=row.id,
        commodity=row.commodity,
        direction=row.direction.value if row.direction else None,
        magnitude=_float(row.magnitude),
        unit=row.unit,
        previous_value=_float(row.previous_value),
        new_value=_float(row.new_value),
        effective_date=row.effective_date,
        evidence=row.evidence,
    )


def fact_row(row, article: Article) -> schemas.FactRowOut:
    """A fact with the article it came from attached."""
    base = fact(row)
    return schemas.FactRowOut(
        **base.model_dump(),
        article_id=article.id,
        article_title=article.display_title,
        source_name=article.source.name if article.source else None,
        published_at=article.published_at,
        url=_link(article.url),
    )


def market_analysis(data, choices) -> schemas.MarketAnalysisOut:
    def cited(rows):
        return [schemas.CitedOut(title=c.title, text=c.text, refs=c.refs) for c in rows]

    return schemas.MarketAnalysisOut(
        window_days=data.window_days,
        window_choices=list(choices),
        items=[
            schemas.MarketEvidenceOut(
                index=i.index, article_id=i.article_id, title=i.title,
                source_name=i.source_name, published_at=i.published_at, topic=i.topic,
                urgency=i.urgency, summary=i.summary, why=i.why, figures=i.figures, band=i.band,
            )
            for i in data.items
        ],
        themes=cited(data.themes),
        effects=cited(data.effects),
        watch=cited(data.watch),
        overall=data.overall,
        gaps=data.gaps,
        written=data.written,
        model_available=data.model_available,
        limitation=data.limitation,
    )


def competitive_analysis(data, choices) -> schemas.CompetitiveAnalysisOut:
    return schemas.CompetitiveAnalysisOut(
        window_days=data.window_days,
        window_choices=list(choices),
        rows=[
            schemas.CompetitorRowOut(
                company_id=r.company_id, name=r.name, relationship=r.relationship,
                scale=r.scale, mentions=r.mentions, developments=r.developments,
                findings=r.findings, notices=r.notices, kinds=dict(r.kinds), latest=r.latest,
            )
            for r in data.rows
        ],
        items=[
            schemas.EvidenceItemOut(
                index=i.index, company_id=i.company_id, company=i.company, source=i.source,
                kind=i.kind, headline=i.headline, evidence=i.evidence,
                occurred_on=i.occurred_on, url=_site_link(i.url), verification=i.verification,
            )
            for i in data.items
        ],
        briefs=[
            schemas.CompanyBriefOut(
                company_id=b.company_id, name=b.name, summary=b.summary,
                moves=[schemas.MoveOut(text=m.text, refs=m.refs) for m in b.moves],
                pressure=b.pressure, why=b.why,
            )
            for b in data.briefs
        ],
        overall=data.overall,
        gaps=data.gaps,
        written=data.written,
        model_available=data.model_available,
        limitation=data.limitation,
    )


def opportunities(data, window: int, choices) -> schemas.OpportunitiesOut:
    ledger = data.ledger
    return schemas.OpportunitiesOut(
        savings=[impact_change(change) for change in ledger.savings],
        saving_low=_float(ledger.saving_low) or 0.0,
        saving_high=_float(ledger.saving_high) or 0.0,
        currency=ledger.currency,
        can_price=ledger.can_price,
        tenders=[event(item.article, item.match) for item in data.tenders],
        tenders_total=data.tenders_total,
        disruptions=[
            schemas.DisruptionOut(
                company_id=row.company.id,
                company_name=row.company.name,
                notice=company_notice(row.notice),
            )
            for row in data.disruptions
        ],
        window_days=window,
        window_choices=list(choices),
    )


def market(row) -> schemas.MarketOut:
    return schemas.MarketOut(
        slug=row.slug,
        label=row.label,
        mine=row.mine,
        article_count=row.article_count,
        urgent_count=row.urgent_count,
        topics=[
            schemas.MarketTopicOut(topic=t.topic, count=t.count, urgent=t.urgent)
            for t in row.topics
        ],
        latest=[
            schemas.MarketHeadlineOut(
                article_id=h.article_id,
                title=h.title,
                source_name=h.source_name,
                published_at=h.published_at,
                topic=h.topic,
                urgency=h.urgency,
            )
            for h in row.latest
        ],
        commodities=[
            schemas.MarketCommodityOut(
                commodity=s.commodity,
                count=s.count,
                unit=s.unit,
                latest_value=s.latest.value if s.latest else None,
                latest_date=s.latest.date if s.latest else None,
                change=s.change,
            )
            for s in row.commodities
        ],
    )


def company_entry(entry) -> schemas.CompanyEntryOut:
    return schemas.CompanyEntryOut(
        key=entry.key,
        name=entry.name,
        mentions=entry.mentions,
        first_seen=entry.first_seen,
        last_seen=entry.last_seen,
        latest_article_id=entry.latest_article_id,
        latest_title=entry.latest_title,
        latest_source=entry.latest_source,
        tracked_id=entry.tracked_id,
        relationship=entry.relationship,
    )


def fact_commodity(summary) -> schemas.FactCommodityOut:
    latest = summary.latest
    return schemas.FactCommodityOut(
        commodity=summary.commodity,
        count=summary.count,
        unit=summary.unit,
        readings=[
            schemas.FactReadingOut(
                date=reading.date,
                value=reading.value,
                article_id=reading.article_id,
                source_name=reading.source_name,
            )
            for reading in summary.readings
        ],
        latest_value=latest.value if latest else None,
        latest_date=latest.date if latest else None,
        change=summary.change,
        plottable=len(summary.readings) >= 2,
    )


def impact(estimate: ImpactEstimate | None) -> schemas.ImpactOut | None:
    """An estimate as the API returns it: percentages first.

    The brief asks for percentage-based figures rather than absolute ones.
    Both are returned, distinctly named, because the estimator computes both
    and discarding one here would mean recomputing it elsewhere. The client
    leads with the percentage.

    The currency comes off the stored row rather than off the profile as it
    stands now, so a figure worked out last month is still reported in the
    currency it was worked out in.
    """
    if estimate is None:
        return None
    return schemas.ImpactOut(
        estimated=estimate.estimated,
        unestimable_reason=estimate.unestimable_reason,
        pct_low=_float(estimate.impact_low_pct),
        pct_high=_float(estimate.impact_high_pct),
        amount_low=_float(estimate.impact_low_amount),
        amount_high=_float(estimate.impact_high_amount),
        currency=estimate.currency or DEFAULT_CURRENCY,
        confidence=estimate.confidence.value if estimate.confidence else None,
        time_horizon=estimate.time_horizon,
        effect_channel=estimate.effect_channel,
        explanation=estimate.explanation,
        assumptions=list(estimate.assumptions or []),
        actions=list(estimate.suggested_actions or []),
        formula_version=estimate.formula_version,
    )


def implication(row) -> schemas.ImplicationOut | None:
    """A stored reading, or None for an empty one."""
    from app.analysis.implications import LABEL

    if row is None or not getattr(row, "why_it_matters", None):
        return None
    return schemas.ImplicationOut(
        why_it_matters=row.why_it_matters,
        what_to_watch=row.what_to_watch or None,
        suggested_actions=list(row.suggested_actions or []),
        basis=[int(n) for n in (row.basis or [])],
        confidence=row.confidence or "low",
        label=LABEL,
    )


def event(
    article: Article,
    match=None,
    estimate: ImpactEstimate | None = None,
    with_facts: bool = False,
    reading=None,
    since=None,
) -> schemas.EventOut:
    """One development. `why` is the sentence the reader sees, not a code.

    `since` is the reader's last-visit line; an item matched after it is new.
    """
    from app.users.feed import explain_match

    return schemas.EventOut(
        id=article.id,
        title=article.display_title,
        summary=article.effective_summary,
        url=_link(article.url),
        published_at=article.published_at or article.fetched_at,
        topic=article.effective_topic.value if article.effective_topic else None,
        category=article.category.value if article.category else None,
        urgency=article.effective_urgency.value if article.effective_urgency else None,
        source=source(article),
        why=explain_match(match) if match is not None else "",
        match_reason=(
            match.reason.value if match is not None and match.reason else None
        ),
        matched_value=match.matched_value if match is not None else None,
        read=bool(match is not None and match.read_at),
        saved=bool(match is not None and match.bookmarked_at),
        feedback=getattr(match, "feedback", None) if match is not None else None,
        note=getattr(match, "note", None) if match is not None else None,
        tags=list(getattr(match, "tags", None) or []) if match is not None else [],
        is_new=bool(
            since is not None
            and match is not None
            and match.matched_at is not None
            and match.matched_at > since
        ),
        facts=[fact(row) for row in article.facts] if with_facts else [],
        impact=impact(estimate),
        implication=implication(reading),
    )


def indicator(item) -> schemas.IndicatorOut:
    return schemas.IndicatorOut(
        commodity=item.commodity,
        label=item.label,
        unit=item.unit or None,
        because=item.because or None,
        points=[
            schemas.IndicatorPoint(date=when, value=value) for when, value in item.points
        ],
        change=item.change,
        direction=item.direction,
        plottable=item.plottable,
    )


def development(
    row: CompanyDevelopment,
    article: Article | None = None,
    company: TrackedCompany | None = None,
) -> schemas.DevelopmentOut:
    return schemas.DevelopmentOut(
        id=row.id,
        kind=row.kind.value,
        verification=row.verification.value,
        headline=row.headline,
        evidence=row.evidence,
        location=row.location,
        occurred_on=row.occurred_on,
        amount=_float(row.amount),
        amount_unit=row.amount_unit,
        article_id=row.article_id,
        article_title=article.display_title if article is not None else None,
        source_name=(
            article.source.name if article is not None and article.source else None
        ),
        company_id=company.id if company is not None else None,
        company_name=company.name if company is not None else None,
    )


def company_notice(row) -> schemas.CompanyNoticeOut:
    """One notice from a company's own website, in its own words."""
    return schemas.CompanyNoticeOut(
        id=row.id,
        url=_link(row.url),
        text=row.text,
        first_seen_at=row.first_seen_at,
        last_seen_at=row.last_seen_at,
        gone_at=row.gone_at,
        still_up=row.gone_at is None,
    )


def competitor(
    company: TrackedCompany,
    mentions: int = 0,
    development_count: int = 0,
    latest: CompanyDevelopment | None = None,
) -> schemas.CompetitorOut:
    return schemas.CompetitorOut(
        id=company.id,
        name=company.name,
        relationship=company.relationship_type.value,
        status=company.status.value,
        sector=company.sector,
        scale=company.scale.value if company.scale else "unknown",
        website=company.website,
        head_office=company.head_office,
        notes=company.notes,
        suggestion_note=company.suggestion_note,
        competitor_type=company.competitor_type.value,
        evidence_level=company.evidence_level.value,
        evidence_article_id=company.evidence_article_id,
        evidence_url=_link_or_none(company.evidence_url),
        evidence_snippet=company.evidence_snippet,
        confidence=_float(company.confidence),
        location=company.location,
        mentions=mentions,
        development_count=development_count,
        latest=development(latest) if latest is not None else None,
        verification_status=(
            company.verification_status.value if company.verification_status else "unchecked"
        ),
        last_verified_at=company.last_verified_at,
        last_mentioned_at=company.last_mentioned_at,
        flags=verification.flags(company),
    )


def social_profile(row, post_count: int = 0) -> schemas.SocialProfileOut:
    """One verified account, with the reason it may or may not be read.

    The limitation comes from `app/social/platforms.py` rather than being
    written here, so a change in a platform's terms is one edit in one file
    and this stays a renderer.
    """
    from app.social import platforms

    platform = platforms.by_key(row.platform)
    return schemas.SocialProfileOut(
        id=row.id,
        platform=row.platform.value,
        platform_label=platform.label,
        handle=row.handle,
        url=_link(row.url),
        verification=row.verification.value,
        evidence_url=_link_or_none(row.evidence_url),
        evidence_note=row.evidence_note,
        verified_at=row.verified_at,
        collection_limitation=platforms.limitation_for(platform),
        setup_required=platform.setup,
        post_count=post_count,
    )


def engagement(summary) -> schemas.SocialEngagementOut | None:
    """The engagement arithmetic, as the wire shape.

    A straight copy: everything interesting about these numbers was decided
    in `app/social/engagement.py`, and a serialiser that rounded or defaulted
    anything here would be making a second judgement in the one place nobody
    would think to look for one.
    """
    if summary is None:
        return None

    def figure(value):
        if value is None:
            return None
        return schemas.EngagementFigureOut(typical=value.typical, counted=value.counted)

    return schemas.SocialEngagementOut(
        posts_counted=summary.posts_counted,
        window_days=summary.window_days,
        cadence_days=summary.cadence_days,
        views=figure(summary.views),
        likes=figure(summary.likes),
        comments=figure(summary.comments),
        direction=summary.direction,
        change=summary.change,
        best_post_id=summary.best_post_id,
        best_post_url=_link_or_none(summary.best_post_url),
        best_post_views=summary.best_post_views,
        limitation=summary.limitation,
    )


def social_post(row) -> schemas.SocialPostOut:
    return schemas.SocialPostOut(
        id=row.id,
        url=_link(row.url),
        title=row.title,
        body=row.body,
        published_at=row.published_at,
        view_count=row.view_count,
        like_count=row.like_count,
        comment_count=row.comment_count,
    )


def impact_change(change) -> schemas.ImpactChangeOut:
    """One priced change, band ends absolute and smallest first.

    A saving is stored as a negative band, so its stored order reads
    backwards -- "Rs 3,800 to Rs 2,400" looks like a mistake and undermines
    the figure beside it. The sign is carried by `is_saving` instead, which
    is one field the client cannot misread.
    """
    estimate, article = change.estimate, change.article
    return schemas.ImpactChangeOut(
        article_id=article.id,
        title=article.display_title,
        url=_link(article.url),
        published_at=article.published_at,
        topic=article.effective_topic.value if article.effective_topic else None,
        amount_low=change.smaller,
        amount_high=change.larger,
        pct_low=_float(estimate.impact_low_pct),
        pct_high=_float(estimate.impact_high_pct),
        currency=estimate.currency or DEFAULT_CURRENCY,
        is_saving=change.is_saving,
        confidence=estimate.confidence.value if estimate.confidence else None,
        time_horizon=estimate.time_horizon,
        effect_channel=estimate.effect_channel,
    )


def impact_ledger(data) -> schemas.ImpactLedgerOut:
    """The impact page, already assembled by `app/impact/ledger.py`.

    A renderer and nothing more: every total here is a property on the
    ledger, computed once beside the deduplication rule that makes it
    meaningful rather than re-added in the serialiser.
    """
    from app.impact.ledger import _reasons

    return schemas.ImpactLedgerOut(
        currency=data.currency,
        cost_low=data.cost_low,
        cost_high=data.cost_high,
        saving_low=data.saving_low,
        saving_high=data.saving_high,
        costs=[impact_change(change) for change in data.costs],
        savings=[impact_change(change) for change in data.savings],
        months=[
            schemas.ImpactMonthOut(
                month=month.month,
                low=month.low,
                high=month.high,
                changes=month.changes,
            )
            for month in data.months
        ],
        unpriced_reasons=[
            schemas.ImpactReasonOut(reason=reason, count=count)
            for reason, count in _reasons(data.unpriced)
        ],
        unpriced_count=len(data.unpriced),
        considered=data.considered,
        priced_count=data.priced_count,
        can_price=data.can_price,
    )


def impact_working(estimate: ImpactEstimate, article: Article | None) -> schemas.ImpactWorkingOut:
    """How one figure was arrived at, out of the stored audit trail.

    Everything read here is a snapshot taken when the estimate was made.
    Explaining a figure with today's coefficients and today's profile would
    not be explaining that figure, which is the whole reason those columns
    exist.
    """
    facts = [
        schemas.ImpactFactOut(
            commodity=row.get("commodity"),
            direction=row.get("direction"),
            magnitude=row.get("magnitude"),
            unit=row.get("unit"),
            previous_value=row.get("previous_value"),
            new_value=row.get("new_value"),
            evidence=row.get("evidence"),
        )
        for row in (estimate.facts_used or [])
        if isinstance(row, dict)
    ]
    coefficients = [
        schemas.ImpactCoefficientOut(
            key=key,
            low=float(value.get("low", 0)),
            high=float(value.get("high", 0)),
            edited=bool(value.get("edited", False)),
        )
        for key, value in sorted((estimate.coefficients_used or {}).items())
        if isinstance(value, dict)
    ]

    return schemas.ImpactWorkingOut(
        article_id=estimate.article_id,
        title=article.display_title if article is not None else None,
        estimated=estimate.estimated,
        unestimable_reason=estimate.unestimable_reason,
        amount_low=_float(estimate.impact_low_amount),
        amount_high=_float(estimate.impact_high_amount),
        pct_low=_float(estimate.impact_low_pct),
        pct_high=_float(estimate.impact_high_pct),
        currency=estimate.currency or DEFAULT_CURRENCY,
        confidence=estimate.confidence.value if estimate.confidence else None,
        time_horizon=estimate.time_horizon,
        effect_channel=estimate.effect_channel,
        explanation=estimate.explanation,
        assumptions=list(estimate.assumptions or []),
        actions=list(estimate.suggested_actions or []),
        facts=facts,
        coefficients=coefficients,
        profile_snapshot=dict(estimate.profile_snapshot or {}),
        formula_version=estimate.formula_version,
        computed_at=estimate.created_at,
    )


def social_finding(row) -> schemas.SocialFindingOut:
    """One finding, with the upload it was read from attached.

    The platform comes off the post's profile rather than being stored on
    the finding. Denormalising it would have been a third copy of a fact the
    row already reaches in two steps, and the only caller loads the post
    anyway to get its URL.
    """
    from app.social import platforms

    post = row.post
    platform = platforms.by_key(post.profile.platform)
    return schemas.SocialFindingOut(
        id=row.id,
        kind=row.kind.value,
        verification=row.verification.value,
        headline=row.headline,
        evidence=row.evidence,
        location=row.location,
        occurred_on=row.occurred_on,
        post_id=post.id,
        post_url=_link(post.url),
        platform=post.profile.platform.value,
        platform_label=platform.label,
    )


def overview(data, currency: str = DEFAULT_CURRENCY, since=None) -> schemas.OverviewOut:
    """The overview, already assembled and ranked by `app/users/overview.py`.

    Exposure is converted to a percentage as well as an amount. The
    percentage is the share of monthly cost and is what the client leads
    with; it is derived from the same estimates, not recomputed.

    `currency` is the business's own, passed in rather than read off a user
    here, because this function is deliberately given assembled data and no
    session.
    """
    return schemas.OverviewOut(
        stats=schemas.OverviewStatsOut(
            total_items=data.total_items,
            urgent_count=data.urgent_count,
            specific_count=data.specific_count,
            daily=[
                schemas.DailyCountOut(date=day, total=total, urgent=urgent, specific=specific)
                for day, total, urgent, specific in getattr(data, "daily", [])
            ],
            previous_total=getattr(data, "previous_total", 0),
            previous_urgent=getattr(data, "previous_urgent", 0),
            previous_specific=getattr(data, "previous_specific", 0),
            priced_count=data.priced_count,
            exposure_pct_low=data.exposure_pct_low,
            exposure_pct_high=data.exposure_pct_high,
            exposure_amount_low=data.exposure_low,
            exposure_amount_high=data.exposure_high,
            currency=currency,
            can_price=data.can_price,
        ),
        risks=[
            event(i.article, i.match, i.estimate, reading=i.implication, since=since)
            for i in data.risks
        ],
        opportunities=[
            event(i.article, i.match, i.estimate, reading=i.implication, since=since)
            for i in data.opportunities
        ],
        recent=[
            event(i.article, i.match, i.estimate, reading=i.implication, since=since)
            for i in data.recent
        ],
        indicators=[indicator(i) for i in data.indicators],
        companies=[
            schemas.CompanyMentionOut(
                id=company.id,
                name=company.name,
                mentions=count,
                latest_headline=article.display_title if article is not None else None,
                latest_article_id=article.id if article is not None else None,
            )
            for company, count, article in data.competitor_moves
        ],
    )


# -- what a business depends on ----------------------------------------------


def dependency(row, found=None) -> schemas.DependencyOut:
    """One dependency row, with whatever price we hold for it.

    `found` is its `History`, built for the whole list in one query rather
    than one per row -- a construction profile has thirty-one of them, and
    thirty-one round trips to draw one grid is how a page gets slow without
    anybody noticing. It may be None, and it may hold no points; both mean
    "no price yet", which the card states rather than hiding the row.
    """
    latest = found.latest if found is not None else None
    return schemas.DependencyOut(
        slug=row.slug,
        label=row.label,
        category=row.category,
        # The unit a publication actually used beats the one we expected.
        unit=(found.unit if found is not None else None) or row.unit,
        source=row.source,
        enabled=row.enabled,
        observations=len(found.points) if found is not None else 0,
        latest_value=latest.value if latest else None,
        change=found.change if found is not None else None,
        direction=found.direction if found is not None else "unchanged",
    )


def observation(point) -> schemas.ObservationOut:
    return schemas.ObservationOut(
        date=point.date,
        value=point.value,
        unit=point.unit,
        article_id=point.article_id,
        source_name=point.source_name,
        evidence=point.evidence,
        corroborations=point.corroborations,
    )


def dependency_history(found, ranges: list[str]) -> schemas.DependencyHistoryOut:
    """A price series, with the derived figures computed once here.

    `change`, `direction` and the rest are properties on the domain object.
    Serialising them rather than letting the client recompute keeps one
    definition of what "the change" means -- between the last two recorded
    prices, not across the window edges.
    """
    return schemas.DependencyHistoryOut(
        slug=found.slug,
        label=found.label,
        unit=found.unit,
        category=found.category,
        range_key=found.range_key,
        ranges=ranges,
        points=[observation(point) for point in found.points],
        searched_terms=found.searched_terms,
        latest=observation(found.latest) if found.latest else None,
        previous=observation(found.previous) if found.previous else None,
        change=found.change,
        window_change=found.window_change,
        direction=found.direction,
        has_data=found.has_data,
        plottable=found.plottable,
    )

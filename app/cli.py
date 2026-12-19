"""MarketGrind command line.

    python -m app.cli verify-sources [--write]
    python -m app.cli collect
    python -m app.cli test-groq
    python -m app.cli analyse [--limit N]
    python -m app.cli review [--limit N]
    python -m app.cli create-admin
    python -m app.cli seed-demo [--purge]
    python -m app.cli newsrooms [--company NAME] [--dry-run]
    python -m app.cli social [--company NAME] [--discover-only|--collect-only]
    python -m app.cli match
    python -m app.cli send [--kind digest|immediate|both]
    python -m app.cli test-email you@example.pk
    python -m app.cli preview-email

Kept on argparse rather than a CLI framework so the dependency list stays as
the brief specified it.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app import countries
from app.logging import configure_logging, get_logger

log = get_logger("cli")
SOURCES_FILE = Path("config/sources.yaml")


def cmd_verify_sources(args: argparse.Namespace) -> int:
    from app.sources.verify import build_yaml, format_report, verify_all

    print("Investigating Pakistani sources. This is deliberately slow -- one")
    print("request at a time per site, with a gap between them.\n")

    results = verify_all(workers=args.workers, per_domain_delay=args.delay)

    # Write the files *before* printing anything. A verification run takes
    # minutes of polite fetching, and the first version of this printed first
    # and lost the whole run to a console encoding error on an Urdu headline.
    if args.write:
        SOURCES_FILE.parent.mkdir(parents=True, exist_ok=True)
        SOURCES_FILE.write_text(build_yaml(results), encoding="utf-8")

    report = format_report(results)
    if args.report_file:
        Path(args.report_file).write_text(report, encoding="utf-8")

    print(report)
    if args.report_file:
        print(f"Report written to {args.report_file}")
    if args.write:
        print(f"Wrote {SOURCES_FILE}")
    else:
        print("Nothing written. Re-run with --write to update config/sources.yaml.")
    return 0


def cmd_sync_sources(args: argparse.Namespace) -> int:
    """Load config/sources.yaml into the database."""
    from app.db import session_scope
    from app.sources.collector import sync_sources

    with session_scope() as db:
        created, updated = sync_sources(db)
    print(f"Sources synced: {created} added, {updated} updated.")
    return 0


def cmd_collect(args: argparse.Namespace) -> int:
    """Fetch every source that is due."""
    from app.db import session_scope
    from app.sources.collector import run_collection, sync_sources

    with session_scope() as db:
        if not args.no_sync:
            sync_sources(db)

    with session_scope() as db:
        stats = run_collection(db, limit=args.limit)

    print("")
    print(f"Run {stats.run_id}")
    print(f"  sources attempted : {stats.sources_attempted}")
    print(f"  succeeded         : {stats.sources_ok}")
    print(f"  failed            : {stats.sources_failed}")
    print(f"  items found       : {stats.items_found}")
    print(f"  new articles      : {stats.items_new}")
    print(f"  duplicate URLs    : {stats.duplicates_url}")
    print(f"  duplicate text    : {stats.duplicates_content}")
    print(f"  stories created   : {stats.stories_created}")
    print(f"  joined a story    : {stats.stories_joined}")
    if stats.errors:
        print("\n  failures:")
        for slug, error in stats.errors:
            print(f"    {slug}: {error[:110]}")
    return 0


# -- Phase 3: language and analysis -----------------------------------------


def cmd_test_groq(args: argparse.Namespace) -> int:
    """Prove the key works and the configured model id still exists.

    Model ids get retired. Checking the configured one against the live list
    is the difference between finding that out here, in one second, and
    finding it out as a wall of failed analyses at three in the morning.
    """
    from app.analysis.groq_client import GroqClient, GroqNotConfigured
    from app.config import get_settings

    settings = get_settings()
    client = GroqClient()

    if not client.configured:
        print("GROQ_API_KEY is not set.")
        print("Put it in .env (that file is gitignored) and run this again.")
        print("See .env.example for the full list of settings.")
        return 1

    print(f"Configured model: {settings.groq_model}")

    try:
        models = client.available_models()
    except GroqNotConfigured as exc:
        print(f"Not configured: {exc}")
        return 1
    except Exception as exc:
        print(f"Could not list models: {type(exc).__name__}: {exc}")
        models = []

    if models:
        print(f"Models this key can use ({len(models)}):")
        for model_id in models:
            marker = "  <- configured" if model_id == settings.groq_model else ""
            print(f"  {model_id}{marker}")
        if settings.groq_model not in models:
            print()
            print(f"WARNING: {settings.groq_model} is not in that list.")
            print("Set GROQ_MODEL in .env to one of the ids above.")

    print()
    print("Making one real call...")
    result = client.health_check()
    if result.ok:
        print(f"  OK in {result.latency_ms} ms, {result.total_tokens} tokens.")
        return 0

    print(f"  Failed: {result.error}")
    if result.rate_limited:
        print("  That was a rate limit, not a bad key. Wait and try again.")
    return 1


def cmd_test_gemini(args: argparse.Namespace) -> int:
    """Prove the Gemini key works and the configured model id still exists.

    The same check as `test-groq`, for the same reason: model ids get retired,
    and Google's answer to a retired one is an HTTP 404 that names the
    replacement. Finding that out here takes a second. Finding it out from a
    user whose business profile silently fell back to the other model takes
    rather longer.
    """
    import httpx

    from app.analysis.gemini_client import API_BASE, GeminiClient
    from app.analysis.charter import system_prompt
    from app.config import get_settings
    from app.models.enums import LlmPurpose

    settings = get_settings()
    client = GeminiClient()

    if not client.configured:
        print("GEMINI_API_KEY is not set.")
        print("The business profiler and competitor classifier will use Groq.")
        print("See .env.example; get a key from https://aistudio.google.com/apikey")
        return 1

    print(f"Configured model: {settings.gemini_model}")

    key = settings.gemini_api_key.get_secret_value()
    try:
        listing = httpx.get(f"{API_BASE}/models", params={"key": key}, timeout=30)
    except httpx.HTTPError as exc:
        print(f"Could not list models: {type(exc).__name__}: {exc}")
        listing = None

    if listing is not None and listing.status_code == 200:
        usable = [
            model["name"].removeprefix("models/")
            for model in listing.json().get("models", [])
            if "generateContent" in model.get("supportedGenerationMethods", [])
        ]
        print(f"Models this key can use ({len(usable)}):")
        for model_id in usable:
            marker = "  <- configured" if model_id == settings.gemini_model else ""
            print(f"  {model_id}{marker}")
        if settings.gemini_model not in usable:
            print()
            print(f"WARNING: {settings.gemini_model} is not in that list.")
            print("Set GEMINI_MODEL in .env to one of the ids above.")
    elif listing is not None:
        print(f"Listing models failed: HTTP {listing.status_code}")
        if listing.status_code in (401, 403):
            print("  That is an authentication failure. An AI Studio API key")
            print("  (from https://aistudio.google.com/apikey) is what this needs;")
            print("  an OAuth access token is rejected with 401.")

    print()
    print("Making one real call...")
    result = client.complete(
        system=system_prompt("health_check"),
        user='Reply with exactly {"ok": true}.',
        purpose=LlmPurpose.HEALTH_CHECK,
        max_tokens=512,
    )
    if result.ok:
        print(f"  OK in {result.latency_ms} ms, {result.total_tokens} tokens.")
        print(f"  Replied: {(result.text or '').strip()[:120]}")
        return 0

    print(f"  Failed: {result.error}")
    if result.rate_limited:
        print("  That was a rate limit, not a bad key. Wait and try again.")
    return 1


def cmd_llm_status(args: argparse.Namespace) -> int:
    """Which model answers which question in this deployment."""
    from app.analysis import llm

    state = llm.describe()
    for name in ("groq", "gemini"):
        row = state[name]
        mark = "configured" if row["configured"] else "NOT configured"
        print(f"{name:8} {mark:16} {row['model']}")
    print()
    print(f"Per-article work      -> groq ({state['groq']['model']})")
    print(f"Gemini tier           -> {state['gemini']['tier']}")
    print("Judgement work, by task:")
    for row in state["routing"]:
        flag = "  (reader's business data)" if row["business_data"] else ""
        print(f"  {row['task']:26} -> {row['provider']}{flag}")
    if state["gemini"]["tier"] == "free":
        print()
        print("On the free tier Google may use prompts to improve its products, so")
        print("tasks carrying a reader's business data stay on Groq. Set")
        print("GEMINI_TIER=paid once the key is on a billed project.")
    return 0


def cmd_extract(args: argparse.Namespace) -> int:
    """Fetch the article text behind collected headlines.

    Prints the breakdown rather than just a count, because the interesting
    number is not how many succeeded -- it is how many came back empty, which
    is what a paywall or a JavaScript-rendered page looks like from here.
    """
    from app.db import session_scope
    from app.sources.extract import coverage, run_extraction

    with session_scope() as db:
        stats = run_extraction(db, budget=args.limit)
    print(stats.summary_line())

    if stats.by_source:
        print()
        print("Stored, by source:")
        for slug, count in sorted(stats.by_source.items(), key=lambda kv: -kv[1]):
            print(f"  {count:4}  {slug}")

    with session_scope() as db:
        counts = coverage(db)
    total = sum(counts.values()) or 1
    print()
    print("Articles collected in the last 7 days:")
    for status, count in sorted(counts.items(), key=lambda kv: -kv[1]):
        print(f"  {count:5}  {status:11} {count / total * 100:5.1f}%")
    print()
    print(
        "Only articles with a body can produce a figure, so the 'done' share"
    )
    print("is the ceiling on how much of the impact estimator can ever fire.")
    return 0


def cmd_analyse(args: argparse.Namespace) -> int:
    """Run one analysis pass over pending articles."""
    from app.analysis.groq_client import GroqNotConfigured
    from app.analysis.pipeline import run_analysis
    from app.db import session_scope

    try:
        with session_scope() as db:
            stats = run_analysis(db, limit=args.limit)
    except GroqNotConfigured as exc:
        print(str(exc))
        return 1

    print(stats.summary_line())
    if stats.errors:
        print()
        print(f"{len(stats.errors)} problems:")
        for article_id, message in stats.errors[:10]:
            print(f"  article {article_id}: {message}")
    return 0


def cmd_review(args: argparse.Namespace) -> int:
    """Print recently analysed articles for the Phase 3 review.

    This is the command the brief's review step is about: real Pakistani
    articles, our own summaries, and the figures we kept -- with the evidence
    sentence beside each one so the model's reading can be checked against
    what the article actually said.

    Only the headline, the source, our summary and our extracted figures are
    shown. The article body is never printed: it is internal, and the rule
    does not stop applying because the reader is an admin.
    """
    from sqlalchemy import select

    from app.db import session_scope
    from app.models.content import Article
    from app.models.enums import AnalysisStatus

    with session_scope() as db:
        articles = list(
            db.scalars(
                select(Article)
                .where(Article.analysis_status == AnalysisStatus.DONE)
                .order_by(Article.analysed_at.desc())
                .limit(args.limit)
            )
        )

        if not articles:
            print("Nothing analysed yet. Run: python -m app.cli collect, then analyse.")
            return 0

        for article in articles:
            relevance = "RELEVANT" if article.relevant else "not relevant"
            print("=" * 78)
            print(f"{article.display_title}")
            if article.title_translated:
                print(f"  (original: {article.title})")
            print(
                f"  {article.source.name if article.source else '?'}"
                f" | {article.original_language.value}"
                f" | {relevance}"
                f" | {article.topic.value if article.topic else '-'}"
                f" | urgency {article.urgency.value if article.urgency else '-'}"
            )
            print(f"  {article.url}")
            print()
            print(f"  SUMMARY: {article.summary or '(none)'}")

            if article.companies:
                print(f"  COMPANIES: {', '.join(c.name for c in article.companies)}")
            if article.cities:
                print(f"  CITIES: {', '.join(c.city for c in article.cities)}")
            if article.industries:
                print(f"  INDUSTRIES: {', '.join(i.industry for i in article.industries)}")

            if article.facts:
                print("  FIGURES KEPT (each verified against the article text):")
                for fact in article.facts:
                    bits = [
                        fact.commodity or "?",
                        fact.direction.value if fact.direction else "",
                        f"{fact.magnitude}" if fact.magnitude is not None else "",
                        fact.unit or "",
                    ]
                    print(f"    - {' '.join(b for b in bits if b)}")
                    if fact.previous_value is not None or fact.new_value is not None:
                        print(f"      {fact.previous_value} -> {fact.new_value}")
                    if fact.evidence:
                        print(f'      evidence: "{fact.evidence[:160]}"')
            else:
                print("  FIGURES KEPT: none")
            print()

    print("=" * 78)
    print(f"{len(articles)} articles. Nothing above was calculated -- every figure")
    print("shown was read from the article and checked against its text.")
    return 0


# -- Phase 4: the admin portal ----------------------------------------------


def cmd_create_admin(args: argparse.Namespace) -> int:
    """Create or update an administrator.

    The password is asked for interactively and is never taken from the
    command line, because a command line ends up in shell history and in the
    process list where any other user on the machine can read it.
    """
    import getpass

    from sqlalchemy import select

    from app.db import session_scope
    from app.models.user import User
    from app.web.security import hash_password

    email = (args.email or input("Email: ")).strip().lower()
    if "@" not in email:
        print("That does not look like an email address.")
        return 1

    with session_scope() as db:
        user = db.scalars(select(User).where(User.email == email)).first()
        existing = user is not None

        if existing:
            print(f"{email} already exists. This resets the password and grants admin.")

        password = getpass.getpass("Password: ")
        if len(password) < 12:
            print("Too short. Use at least 12 characters.")
            return 1
        if password != getpass.getpass("Password again: "):
            print("Those did not match.")
            return 1

        if user is None:
            user = User(
                email=email,
                full_name=args.name or email.split("@")[0],
                password_hash=hash_password(password),
            )
            db.add(user)
        else:
            user.password_hash = hash_password(password)

        user.is_admin = True
        user.is_active = True

    print(f"{'Updated' if existing else 'Created'} administrator {email}.")
    print("Sign in at /admin/login")
    return 0


from app.sources import DEMO_MARKER


def cmd_seed_demo(args: argparse.Namespace) -> int:
    """Write obviously fake data, for looking at the UI.

    EVERYTHING this writes is fake. It exists so that the admin pages can be
    seen with something in them before real collection has run. No article
    here is a real Pakistani article and no figure in it is a real figure.

    `--purge` removes it all again.
    """
    import datetime as dt
    import random

    from sqlalchemy import delete, select

    from app.db import session_scope
    from app.models.content import Article, ArticleContent, ExtractedFact
    from app.models.enums import (
        AnalysisStatus,
        Category,
        EventType,
        ExtractionStatus,
        Language,
        Sentiment,
        SourceMethod,
        SourceStatus,
        Topic,
        TranslationStatus,
        Urgency,
    )
    from app.models.source import Source
    from app.sources.normalize import title_key, url_hash

    with session_scope() as db:
        ids = list(db.scalars(select(Article.id).where(Article.url.like(f"%{DEMO_MARKER}%"))))
        if ids:
            db.execute(delete(ExtractedFact).where(ExtractedFact.article_id.in_(ids)))
            db.execute(delete(ArticleContent).where(ArticleContent.article_id.in_(ids)))
            db.execute(delete(Article).where(Article.id.in_(ids)))
        if args.purge:
            print(f"Removed {len(ids)} demo articles.")
            return 0

        source = db.scalars(select(Source).where(Source.slug == "demo-source")).first()
        if source is None:
            source = Source(
                slug="demo-source",
                name="DEMO SOURCE (not real)",
                domain=DEMO_MARKER,
                tier="2",
                tier_rank=20,
                category=Category.ECONOMY,
                language=Language.ENGLISH,
                method=SourceMethod.RSS,
                feed_url=f"https://{DEMO_MARKER}/feed",
                enabled=False,
                credibility=1,
                status=SourceStatus.UNKNOWN,
                notes="Demo data only. Written by: python -m app.cli seed-demo",
            )
            db.add(source)
            db.flush()

        samples = [
            ("DEMO: Petrol price raised by Rs2 per litre", Topic.FUEL, Urgency.HIGH,
             EventType.PRICE_CHANGE, Sentiment.NEGATIVE, True,
             "A fictional fuel price change, here to show how a high-urgency alert looks.",
             ("petrol", "up", 2, "PKR_per_litre", 251.5, 253.5)),
            # The before-and-after pair on these is what lets the Phase 8
            # estimator do anything with them. A demo whose every cost card
            # says "we cannot estimate this" would misrepresent the product
            # rather than show it.
            ("DEMO: State Bank holds the policy rate at 11pc", Topic.INTEREST_RATE_SBP,
             Urgency.MEDIUM, EventType.RATE_DECISION, Sentiment.NEUTRAL, True,
             "A fictional monetary policy decision. No figure here is real.",
             ("policy_rate", "unchanged", None, "percent", 11.0, 11.0)),
            ("DEMO: Cement prices up Rs30 a bag in Punjab", Topic.COMMODITY_PRICES,
             Urgency.HIGH, EventType.PRICE_CHANGE, Sentiment.NEGATIVE, True,
             "A fictional commodity move, for the construction industry.",
             ("cement", "up", 30, "PKR_per_bag", 1180, 1210)),
            ("DEMO: Protest closes the M-2 near Sheikhupura", Topic.ROAD_CLOSURE_PROTEST,
             Urgency.HIGH, EventType.PROTEST_CLOSURE, Sentiment.NEGATIVE, True,
             "A fictional road closure, to show a local disruption alert.", None),
            ("DEMO: Rupee closes at 310.50 against the dollar", Topic.EXCHANGE_RATE,
             Urgency.MEDIUM, EventType.PRICE_CHANGE, Sentiment.NEUTRAL, True,
             "A fictional exchange rate close.",
             ("usd_pkr", "up", None, "PKR_per_USD", 308.75, 310.5)),
            ("DEMO: A story judged not relevant", Topic.OTHER, Urgency.LOW,
             EventType.OTHER, Sentiment.NEUTRAL, False,
             "Here to show what an article marked not relevant looks like.", None),
        ]

        now = dt.datetime.now(dt.UTC)
        created = 0
        for index, sample in enumerate(samples):
            title, topic, urgency, event, sentiment, relevant, summary, fact = sample
            url = f"https://{DEMO_MARKER}/article/{index + 1}"
            published = now - dt.timedelta(hours=random.randint(1, 60))
            article = Article(
                source_id=source.id,
                url=url,
                url_canonical=url,
                url_hash=url_hash(url),
                title=title,
                title_key=title_key(title),
                published_at=published,
                fetched_at=published + dt.timedelta(minutes=5),
                original_language=Language.ENGLISH,
                translation_status=TranslationStatus.NOT_NEEDED,
                # Demo URLs are on a reserved domain that can never
                # resolve, so the extractor must never queue them: it
                # would spend two attempts each proving that.
                body_status=ExtractionStatus.SKIPPED,
                body_error="demo data; there is no page to fetch",
                analysis_status=AnalysisStatus.DONE,
                analysed_at=published + dt.timedelta(minutes=8),
                relevant=relevant,
                pakistan_relevant=True,
                topic=topic,
                category=Category.ECONOMY,
                event_type=event,
                urgency=urgency,
                sentiment=sentiment,
                summary=summary,
            )
            db.add(article)
            db.flush()
            created += 1

            if fact:
                commodity, direction, magnitude, unit, previous, new = fact
                db.add(
                    ExtractedFact(
                        article_id=article.id,
                        commodity=commodity,
                        direction=direction,
                        magnitude=magnitude,
                        unit=unit,
                        previous_value=previous,
                        new_value=new,
                        evidence="DEMO DATA. This sentence is not from any real article.",
                    )
                )

    print("=" * 70)
    print("DEMO DATA WRITTEN. None of it is real.")
    print("=" * 70)
    print(f"{created} fake articles, on the reserved domain {DEMO_MARKER},")
    print("which cannot resolve, so they can never be mistaken for collected data.")
    print()
    print("Remove it again with: python -m app.cli seed-demo --purge")
    return 0


# -- Phase 6: matching and alerts -------------------------------------------


def cmd_match(args: argparse.Namespace) -> int:
    """Match analysed articles to users."""
    from app.alerts.matching import run_matching
    from app.db import session_scope

    with session_scope() as db:
        stats = run_matching(db, limit=args.limit)
    print(stats.summary_line())
    return 0


def cmd_notices(args: argparse.Namespace) -> int:
    """Read what watched companies are saying on their own pages.

    The cheapest competitor intelligence there is and the most perishable. A
    courier that has stopped accepting orders for fourteen towns says so in a
    banner, and takes it down when the roads reopen -- so a pass that runs
    daily sees the disruption and a pass that runs monthly sees nothing at
    all.

    Fetched through the same polite client as every source: robots.txt
    obeyed, one request per domain at a time, and this application named in
    the user agent. Nothing is read that a site asks us not to.

    Two pages per company at most: their homepage, and the page it links to
    if that page is where they keep their alerts. Several couriers post
    nothing on the homepage and everything on a "Service Alerts" page, and
    reading only the first would show a national carrier that never once has
    a disruption.

    Prints what it found and, for every company it could not help, why --
    which is as much the point as the successes. "No website on file" is a
    different problem from "their robots.txt says no", and only one of them
    is fixable by typing a URL into a profile.
    """
    from sqlalchemy import select

    from app.competitors import notices
    from app.db import session_scope
    from app.models.enums import WatchStatus
    from app.models.user import TrackedCompany
    from app.sources.http import PoliteClient

    found_total = new_total = 0

    with PoliteClient() as client, session_scope() as db:
        companies = list(
            db.scalars(
                select(TrackedCompany)
                .where(TrackedCompany.status == WatchStatus.CONFIRMED)
                .order_by(TrackedCompany.name)
            )
        )
        if not companies:
            print("No confirmed companies to read.")
            return 0

        for company in companies:
            reading = notices.collect(company, client=client)

            if reading.limitation:
                # Nothing was read, so nothing can be known to have gone.
                # Storing the empty reading here marked every live notice as
                # taken down whenever a site was briefly unreachable, and
                # the next good read brought them all back as new.
                print(f"  {company.name}: {reading.limitation}")
                continue

            new, showing = notices.store(db, company, reading.notices)
            found_total += showing
            new_total += new

            # Worth printing even when nothing was found: a company whose
            # alerts page we located is one we will keep up with, and a
            # company read on its homepage alone may be posting elsewhere.
            where = (
                f" (also read {reading.alerts_page_read})"
                if reading.alerts_page_read
                else ""
            )
            if not reading.notices:
                print(f"  {company.name}: read, nothing posted{where}")
                continue
            print(f"  {company.name}: {showing} notice(s), {new} new{where}")
            for notice in reading.notices:
                print(f"      {notice.text[:110]}")

    print()
    print(f"{found_total} notice(s) showing, {new_total} new.")
    return 0


def cmd_requeue_refused(args: argparse.Namespace) -> int:
    """Put back the articles that were written off for somebody else's quota.

    Until the pass learnt the difference, a model call refused for rate
    counted as a failed attempt, and three of those marked the article
    FAILED for good. Two days of exhausted keys wrote off a hundred and
    fifty articles nobody had read. This finds exactly those -- FAILED, with
    a call log, and every call in it a rate limit -- and makes them pending
    again at zero attempts. An article that failed for any other reason is
    left as it is.

    Dry run by default. Pass --apply to commit.
    """
    from sqlalchemy import exists, select

    from app.db import session_scope
    from app.models.content import Article
    from app.models.enums import AnalysisStatus
    from app.models.monitoring import LlmCallLog

    logged = exists().where(LlmCallLog.article_id == Article.id)
    judged = exists().where(
        LlmCallLog.article_id == Article.id,
        (LlmCallLog.ok.is_(True)) | (LlmCallLog.rate_limited.is_(False)),
    )
    with session_scope() as db:
        rows = db.scalars(
            select(Article)
            .where(Article.analysis_status == AnalysisStatus.FAILED, logged, ~judged)
            .order_by(Article.id)
        ).all()
        print(f"{len(rows)} article(s) were failed by rate limits alone.")
        for article in rows[:20]:
            print(f"  {article.id:>6}  {(article.title or '')[:80]}")
        if len(rows) > 20:
            print(f"  ... and {len(rows) - 20} more")
        if not args.apply:
            print("Dry run. Pass --apply to make them pending again.")
            return 0
        for article in rows:
            article.analysis_status = AnalysisStatus.PENDING
            article.analysis_attempts = 0
        print(f"Re-queued {len(rows)} article(s) for the next analysis pass.")
    return 0


#: When the Stage 1 commit (981ca0f) was made: 2026-12-18 21:55:32 +05:00.
#: No deploy of it can be earlier, so it is the safe default for --since.
STAGE1_COMMITTED_AT = "2026-12-18T16:55:32+00:00"


def requeue_failed_query(since):
    """Articles whose analysis failed at or after `since`: marked FAILED, or
    still PENDING after at least one failed attempt. `updated_at` moves on
    every attempt, so it dates the failure."""
    from sqlalchemy import or_, select

    from app.models.content import Article
    from app.models.enums import AnalysisStatus

    return (
        select(Article)
        .where(
            Article.updated_at >= since,
            or_(
                Article.analysis_status == AnalysisStatus.FAILED,
                (Article.analysis_status == AnalysisStatus.PENDING) & (Article.analysis_attempts > 0),
            ),
        )
        .order_by(Article.id)
    )


def cmd_requeue_failed_since(args: argparse.Namespace) -> int:
    """Re-queue articles whose analysis failed since a deploy.

    The Stage 1 commit (981ca0f) shipped an undefined name in the pipeline's
    fact step, so every analysed article carrying a price figure raised,
    counted a failed attempt, and after three was marked FAILED for good.
    This makes every article that failed at or after --since pending again
    at zero attempts. An article that failed for another reason in the same
    window is re-queued too; it will simply be tried again.

    --dry-run prints the count and the first few, and changes nothing.
    """
    import datetime as dt

    from app.db import session_scope
    from app.models.enums import AnalysisStatus

    try:
        since = dt.datetime.fromisoformat(args.since)
    except ValueError:
        print(f"--since must be an ISO date and time, got {args.since!r}")
        return 2
    if since.tzinfo is None:
        since = since.replace(tzinfo=dt.UTC)

    with session_scope() as db:
        rows = db.scalars(requeue_failed_query(since)).all()
        failed = sum(1 for row in rows if row.analysis_status == AnalysisStatus.FAILED)
        print(f"{len(rows)} article(s) failed analysis since {since.isoformat()}: "
              f"{failed} marked failed, {len(rows) - failed} pending after a failed attempt.")
        for article in rows[:20]:
            print(f"  {article.id:>6}  {article.analysis_attempts} attempt(s)  {(article.title or '')[:70]}")
        if len(rows) > 20:
            print(f"  ... and {len(rows) - 20} more")
        if args.dry_run:
            print("Dry run: nothing changed.")
            return 0
        for article in rows:
            article.analysis_status = AnalysisStatus.PENDING
            article.analysis_attempts = 0
        print(f"Re-queued {len(rows)} article(s) at zero attempts for the next analysis pass.")
    return 0


def cmd_prune_matches(args: argparse.Namespace) -> int:
    """Remove matches a corrected rule would no longer make.

    One rule changed and left evidence behind. A commodity price article used
    to reach anybody who followed the "commodity prices" topic, which put
    "Cement prices up Rs30 a bag" in front of a courier who had ticked "Raw
    material prices" -- a reasonable thing to want, and not a request for
    every commodity in the country. The rule now requires the commodity to be
    one they actually buy.

    Rows created under the old rule do not disappear on their own. This finds
    exactly those -- matched on the bare topic, where the topic is commodity
    prices -- and removes them.

    Dry run by default, because this deletes from every account rather than
    one, and a reader who has already read and dismissed one of these would
    see it return if it were ever re-matched. Pass --apply to commit.
    """
    from sqlalchemy import select

    from app.db import session_scope
    from app.models.content import Article
    from app.models.enums import MatchReason, Topic
    from app.models.matching import Match

    from app.alerts.matching import entities_of, load_interests, reason_for
    from app.models.user import User

    with session_scope() as db:
        # Every match is asked the question again with today's rules. The
        # first version of this command knew one corrected rule by name, the
        # second knew two; by the third it was clear the command should know
        # none of them and simply re-run the matcher.
        rows: list[tuple[Match, str]] = []
        interests_by_user: dict[int, object] = {}
        entities: dict[int, tuple] = {}
        for match, article in db.execute(
            select(Match, Article).join(Article, Article.id == Match.article_id)
        ).all():
            if match.user_id not in interests_by_user:
                user = db.get(User, match.user_id)
                interests_by_user[match.user_id] = load_interests(db, user) if user else None
            interests = interests_by_user[match.user_id]
            if interests is None:
                continue
            if article.id not in entities:
                entities[article.id] = entities_of(db, article)
            companies, cities, commodities, labels = entities[article.id]
            # A company match stands even when today's rule would phrase it
            # differently; what is pruned is a match no rule makes at all.
            if reason_for(article, interests, companies, cities, commodities, labels) is None:
                rows.append((match, article.title))

        if not rows:
            print("Nothing to prune.")
            return 0

        print(f"{len(rows)} match(es) the current rule would not create:")
        for match, title in rows[:20]:
            print(f"  user {match.user_id:<4} {title[:70]}")
        if len(rows) > 20:
            print(f"  ... and {len(rows) - 20} more")

        if not args.apply:
            print()
            print("Dry run. Pass --apply to remove them.")
            return 0

        for match, _title in rows:
            db.delete(match)

    print(f"Removed {len(rows)}.")
    return 0


def cmd_newsrooms(args: argparse.Namespace) -> int:
    """Find each watched company's own press feed and register it as a source.

    The free half of competitor intelligence. No key, no developer account,
    nobody's permission to ask for: a press page is published in order to be
    read, and the collector already reads forty newspapers politely.

    Prints what it found and, for every company it could not help, why --
    which is as much the point as the successes. A company with no website
    on file is a different problem from one whose robots.txt says no, and
    only one of them is fixable by typing a URL into the profile.
    """
    from sqlalchemy import select

    from app.competitors import newsroom
    from app.db import session_scope
    from app.models.enums import WatchStatus
    from app.models.user import TrackedCompany

    with session_scope() as db:
        companies = list(
            db.scalars(
                select(TrackedCompany)
                .where(TrackedCompany.status == WatchStatus.CONFIRMED)
                .order_by(TrackedCompany.name)
            )
        )
        if args.company:
            wanted = args.company.lower()
            companies = [c for c in companies if wanted in c.name.lower()]

        if not companies:
            print("No confirmed companies to look at.")
            return 0

        registered = 0
        blocked: list[tuple[str, str]] = []

        for company in companies:
            found = newsroom.discover(company)
            if not found.ok:
                blocked.append((company.name, found.limitation))
                continue
            if not args.dry_run:
                newsroom.register(db, company, found)
            registered += 1
            kind = "feed" if found.feed_url else "page"
            print(f"  {company.name}: {kind} {found.feed_url or found.page_url}")

        print()
        print(f"{registered} of {len(companies)} companies can be collected from.")
        if args.dry_run and registered:
            print("Dry run: nothing was registered. Drop --dry-run to keep these.")

        if blocked:
            print()
            print("Not collectable, and why:")
            for name, why in blocked:
                print(f"  {name}: {why}")
    return 0


def cmd_social(args: argparse.Namespace) -> int:
    """Find each company's social accounts, then collect what may be read.

    Two steps, and the second is deliberately small. Discovery reads each
    company's own website and records the accounts it declares there, for
    all five platforms. Collection then reads the ones a platform lawfully
    permits -- YouTube today -- and reports every account it may not touch
    along with the reason.

    The reasons are the useful half of the output. "LinkedIn forbids it" and
    "no YouTube key is configured" look identical from an empty screen, and
    only one of them is fixable this afternoon.
    """
    from sqlalchemy import select

    from app.db import session_scope
    from app.models.enums import WatchStatus
    from app.models.user import TrackedCompany
    from app.social import collect as social_collect
    from app.social import discovery as social_discovery

    with session_scope() as db:
        companies = list(
            db.scalars(
                select(TrackedCompany)
                .where(TrackedCompany.status == WatchStatus.CONFIRMED)
                .order_by(TrackedCompany.name)
            )
        )
        if args.company:
            wanted = args.company.lower()
            companies = [c for c in companies if wanted in c.name.lower()]

        if not companies:
            print("No confirmed companies to look at.")
            return 0

        total_new = total_units = 0
        notes: list[str] = []

        for company in companies:
            if not args.collect_only:
                found = social_discovery.refresh(db, company)
                if found.found:
                    accounts = ", ".join(
                        f"{item.platform.label}/{item.handle}" for item in found.found
                    )
                    print(f"  {company.name}: {accounts}")
                elif found.limitation:
                    notes.append(f"{company.name}: {found.limitation}")

            if args.discover_only:
                continue

            report = social_collect.for_company(db, company)
            total_new += report.new
            total_units += report.units_spent
            if report.new:
                print(f"    collected {report.new} new post(s)")
            notes.extend(f"{company.name}: {line}" for line in report.skipped)

        print()
        print(
            f"{total_new} new post(s) across {len(companies)} companies, "
            f"{total_units} YouTube quota unit(s) of 10,000 a day."
        )
        if notes:
            print()
            print("Not collected, and why:")
            for line in notes:
                print(f"  {line}")
    return 0


def cmd_implications(args: argparse.Namespace) -> int:
    """Write the readings owed to matched stories, now."""
    from app.analysis.implications import run
    from app.db import session_scope

    with session_scope() as db:
        written = run(db, limit=args.limit)
    print(f"{written} reading(s) written.")
    return 0


def cmd_verify_companies(args: argparse.Namespace) -> int:
    """Check every watched company's website and last mention, now."""
    from app.competitors.verification import run
    from app.db import session_scope

    with session_scope() as db:
        stats = run(db)
    print(stats.summary_line())
    for line in stats.skipped[:20]:
        print(f"  skipped: {line}")
    return 0


def cmd_social_analyse(args: argparse.Namespace) -> int:
    """Read what each company published, and write down what it says.

    A separate command from `social` on purpose. Discovery and collection
    cost a page fetch and a YouTube quota unit; this one calls Gemini once
    per company, and a step that spends money on a model should be asked for
    rather than ridden along with.

    Only posts nothing has read yet. Re-running costs nothing and finds
    nothing until the next collection pass brings new uploads in.
    """
    from sqlalchemy import select

    from app.db import session_scope
    from app.models.enums import WatchStatus
    from app.models.user import TrackedCompany
    from app.social import analyse as social_analyse

    with session_scope() as db:
        companies = list(
            db.scalars(
                select(TrackedCompany)
                .where(TrackedCompany.status == WatchStatus.CONFIRMED)
                .order_by(TrackedCompany.name)
            )
        )
        if args.company:
            wanted = args.company.lower()
            companies = [c for c in companies if wanted in c.name.lower()]

        if not companies:
            print("No confirmed companies to look at.")
            return 0

        total_posts = total_stored = 0
        notes: list[str] = []

        for company in companies:
            report = social_analyse.for_company(db, company)
            if report.limitation:
                notes.append(f"{company.name}: {report.limitation}")
                continue

            total_posts += report.posts_read
            total_stored += report.stored
            print(
                f"  {company.name}: read {report.posts_read} post(s), "
                f"kept {report.stored} finding(s)"
            )
            # Worth printing when it happens. A pass that found things and
            # stored none of them means the evidence check rejected every
            # one, which is a prompt problem rather than a quiet day.
            if report.findings and not report.stored:
                notes.append(
                    f"{company.name}: {report.findings} finding(s) were dropped "
                    "because their quoted words were not in the post"
                )

        print()
        print(
            f"{total_stored} finding(s) from {total_posts} post(s) across "
            f"{len(companies)} companies."
        )
        if notes:
            print()
            print("Nothing read, and why:")
            for line in notes:
                print(f"  {line}")
    return 0


def cmd_send(args: argparse.Namespace) -> int:
    """Send alerts. Digests, immediate alerts, or both."""
    from app.alerts.send import run_digests, run_immediate_alerts
    from app.db import session_scope
    from app.email import EmailError, get_provider

    try:
        provider = get_provider()
    except EmailError as exc:
        print(str(exc))
        return 1

    print(f"Provider: {provider.name}")
    if provider.name == "console":
        print("Nothing will actually be sent. Set EMAIL_PROVIDER in .env to change that.")
    print()

    try:
        if args.kind in ("immediate", "both"):
            with session_scope() as db:
                stats = run_immediate_alerts(db, provider)
            print(f"Immediate: {stats.summary_line()}")
        if args.kind in ("digest", "both"):
            with session_scope() as db:
                stats = run_digests(db, provider)
            print(f"Digest:    {stats.summary_line()}")
    except EmailError as exc:
        print(f"\nEmail is not configured: {exc}")
        return 1
    return 0


def cmd_test_email(args: argparse.Namespace) -> int:
    """Send one real message, to prove the provider works.

    Deliberately not a dry run. The things that break -- a wrong key, an
    unverified sender domain, a DNS record that was never added -- all look
    fine until a message is actually accepted.
    """
    from app.email import EmailError, EmailMessage, get_provider

    try:
        provider = get_provider()
    except EmailError as exc:
        print(str(exc))
        return 1

    check = provider.verify()
    if not check.ok:
        print(f"Not configured: {check.error}")
        return 1

    print(f"Provider: {provider.name}")
    if provider.name == "console":
        print("This is the console provider, so nothing leaves the machine.")
        print("Set EMAIL_PROVIDER=resend or brevo in .env to send for real.\n")

    result = provider.send(
        EmailMessage(
            to=args.to,
            subject="MarketGrind test message",
            html="<p>If you are reading this, email delivery works.</p>",
            text="If you are reading this, email delivery works.",
        )
    )

    if result.ok:
        print(f"Accepted by {result.provider}. Message id: {result.message_id or '(none given)'}")
        return 0
    print(f"Failed: {result.error}")
    return 1


def cmd_preview_email(args: argparse.Namespace) -> int:
    """Write a sample digest and immediate alert to files, and open nothing.

    Proof-reading an email in a terminal is how typography errors ship. These
    files can be opened in a browser, and the text versions read as text.
    """
    import datetime as dt

    from sqlalchemy import select

    from app.alerts.render import render_digest, render_immediate
    from app.alerts.send import unsent_matches
    from app.db import session_scope
    from app.models.matching import Match
    from app.models.user import User

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    with session_scope() as db:
        user = db.scalars(select(User).order_by(User.id).limit(1)).first()
        if user is None:
            print("No users yet. Create one with: python -m app.cli create-admin")
            return 1

        pairs = unsent_matches(db, user.id, since=dt.datetime.min.replace(tzinfo=dt.UTC))
        if not pairs:
            pairs = [
                (match, match_article)
                for match, match_article in _any_matches(db, user.id)
            ]

        if not pairs:
            print("No matches to preview. Run: python -m app.cli match")
            print("If there is nothing to match, try: python -m app.cli seed-demo")
            return 1

        subject, html, text, _ = render_digest(user, pairs)
        (out / "digest.html").write_text(html, encoding="utf-8")
        (out / "digest.txt").write_text(text, encoding="utf-8")
        print(f"digest    {subject}")

        match, article = pairs[0]
        subject, html, text, _ = render_immediate(user, match, article)
        (out / "immediate.html").write_text(html, encoding="utf-8")
        (out / "immediate.txt").write_text(text, encoding="utf-8")
        print(f"immediate {subject}")

    print(f"\nWritten to {out.resolve()}")
    print("Open the .html files in a browser and read the .txt files as text.")
    return 0


# -- Phase 8: the impact estimator -------------------------------------------


def cmd_estimate(args: argparse.Namespace) -> int:
    """Work out cost estimates for recent matches, and show what came back.

    Prints the refusals as well as the answers, and that is the point of the
    command: a run where nine estimates in ten say "we cannot estimate this"
    is a profile question nobody is answering or a formula that is too strict,
    and neither is visible from the figure that *did* come out.
    """
    from app.db import session_scope
    from app.impact.engine import run_estimates
    from app.models.content import Article
    from app.models.impact import ImpactEstimate
    from sqlalchemy import desc, select

    with session_scope() as db:
        written = run_estimates(db, limit=args.limit)

    print(f"{written} estimate(s) written.")
    print()

    with session_scope() as db:
        rows = db.execute(
            select(ImpactEstimate, Article)
            .join(Article, Article.id == ImpactEstimate.article_id)
            .order_by(desc(ImpactEstimate.id))
            .limit(args.show)
        ).all()

        if not rows:
            print("Nothing to show. Run `match` first, and check a user has a profile.")
            return 0

        for estimate, article in rows:
            print(f"#{estimate.id}  user {estimate.user_id}  {estimate.topic}")
            print(f"  {article.display_title[:90]}")
            if not estimate.estimated:
                print(f"  no estimate: {estimate.unestimable_reason}")
            else:
                if estimate.impact_low_amount is not None:
                    # The symbol comes from the currency the estimate was
                    # stored with, not from a literal. "Rs" was correct for
                    # every row in the database, and would have stayed
                    # correct right up until it silently was not.
                    market = countries.country_for_currency(estimate.currency)
                    code = market.code if market else None
                    low = countries.format_money(float(estimate.impact_low_amount), code)
                    high = countries.format_money(float(estimate.impact_high_amount), code)
                    print(f"  {low} to {high} a month")
                if estimate.impact_low_pct is not None:
                    print(
                        f"  {float(estimate.impact_low_pct) * 100:.2f}% to "
                        f"{float(estimate.impact_high_pct) * 100:.2f}% of monthly cost"
                    )
                print(f"  confidence: {estimate.confidence}  horizon: {estimate.time_horizon}")
                print(f"  {estimate.explanation}")
                for line in estimate.assumptions or []:
                    print(f"    assumed: {line}")
            print()
    return 0


def _any_matches(db, user_id: int, limit: int = 8):
    """Recent matches whether or not they have been emailed, for previewing."""
    from sqlalchemy import select

    from app.models.content import Article
    from app.models.matching import Match

    return db.execute(
        select(Match, Article)
        .join(Article, Match.article_id == Article.id)
        .where(Match.user_id == user_id)
        .order_by(Match.matched_at.desc())
        .limit(limit)
    ).all()


def main(argv: list[str] | None = None) -> int:
    # Windows consoles default to cp1252, which cannot encode Urdu, Arabic or
    # even a typographic dash. Without this, printing a headline from Jang or
    # BBC Urdu raises UnicodeEncodeError and takes the whole command with it.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):  # already wrapped, or not a tty
            pass

    configure_logging()
    parser = argparse.ArgumentParser(prog="app.cli", description="MarketGrind tools")
    sub = parser.add_subparsers(dest="command", required=True)

    verify = sub.add_parser(
        "verify-sources",
        help="check every candidate source and report which ones work",
    )
    verify.add_argument("--write", action="store_true", help="write config/sources.yaml")
    verify.add_argument("--workers", type=int, default=6, help="domains in parallel")
    verify.add_argument("--delay", type=float, default=2.0, help="seconds between requests to one site")
    verify.add_argument("--report-file", help="also save the report to this path")
    verify.set_defaults(func=cmd_verify_sources)

    sync = sub.add_parser("sync-sources", help="load config/sources.yaml into the database")
    sync.set_defaults(func=cmd_sync_sources)

    collect = sub.add_parser("collect", help="fetch every source that is due")
    collect.add_argument("--limit", type=int, help="only collect this many sources")
    collect.add_argument(
        "--no-sync", action="store_true", help="skip reloading sources.yaml first"
    )
    collect.set_defaults(func=cmd_collect)

    test_groq = sub.add_parser(
        "test-groq", help="check the API key and the configured model id"
    )
    test_groq.set_defaults(func=cmd_test_groq)

    test_gemini = sub.add_parser(
        "test-gemini", help="check the Gemini key and the configured model id"
    )
    test_gemini.set_defaults(func=cmd_test_gemini)

    llm_status = sub.add_parser(
        "llm-status", help="which model answers which question"
    )
    llm_status.set_defaults(func=cmd_llm_status)

    analyse = sub.add_parser("analyse", help="analyse pending articles with Groq")
    analyse.add_argument("--limit", type=int, default=40, help="articles in this pass")
    analyse.set_defaults(func=cmd_analyse)

    extract = sub.add_parser(
        "extract", help="fetch the article text behind collected headlines"
    )
    extract.add_argument("--limit", type=int, default=60, help="articles in this pass")
    extract.set_defaults(func=cmd_extract)

    review = sub.add_parser(
        "review", help="print recently analysed articles, summaries and figures"
    )
    review.add_argument("--limit", type=int, default=15, help="how many to print")
    review.set_defaults(func=cmd_review)

    create_admin = sub.add_parser("create-admin", help="create or update an administrator")
    create_admin.add_argument("--email", help="skip the prompt for the address")
    create_admin.add_argument("--name", help="full name")
    create_admin.set_defaults(func=cmd_create_admin)

    seed = sub.add_parser(
        "seed-demo",
        help="write obviously fake data, to see the UI before real collection has run",
    )
    seed.add_argument("--purge", action="store_true", help="remove the demo data instead")
    seed.set_defaults(func=cmd_seed_demo)

    newsrooms = sub.add_parser(
        "newsrooms",
        help="find each watched company's own press feed and collect from it",
    )
    newsrooms.add_argument("--company", help="only companies whose name contains this")
    newsrooms.add_argument(
        "--dry-run", action="store_true", help="report what was found, register nothing"
    )
    newsrooms.set_defaults(func=cmd_newsrooms)

    social = sub.add_parser(
        "social",
        help="find each company's social accounts and collect what may be read",
    )
    social.add_argument("--company", help="only companies whose name contains this")
    social.add_argument(
        "--discover-only", action="store_true", help="find accounts, collect nothing"
    )
    social.add_argument(
        "--collect-only", action="store_true", help="skip discovery, collect only"
    )
    social.set_defaults(func=cmd_social)

    implications_cmd = sub.add_parser(
        "implications", help="write why each matched story matters to each kind of business"
    )
    implications_cmd.add_argument("--limit", type=int, default=20)
    implications_cmd.set_defaults(func=cmd_implications)

    verify_companies_cmd = sub.add_parser(
        "verify-companies",
        help="check that each watched company's website still answers and names it",
    )
    verify_companies_cmd.set_defaults(func=cmd_verify_companies)

    social_analyse_cmd = sub.add_parser(
        "social-analyse",
        help="read collected posts and record what each company announced",
    )
    social_analyse_cmd.add_argument(
        "--company", help="only companies whose name contains this"
    )
    social_analyse_cmd.set_defaults(func=cmd_social_analyse)

    match_cmd = sub.add_parser("match", help="match analysed articles to users")
    match_cmd.add_argument("--limit", type=int, default=500, help="articles in this pass")
    match_cmd.set_defaults(func=cmd_match)

    notices_cmd = sub.add_parser(
        "notices",
        help="read what watched companies post on their own pages",
    )
    notices_cmd.set_defaults(func=cmd_notices)

    prune = sub.add_parser(
        "prune-matches",
        help="remove matches a corrected rule would no longer make (dry run by default)",
    )
    prune.add_argument(
        "--apply", action="store_true", help="actually delete them"
    )
    prune.set_defaults(func=cmd_prune_matches)

    requeue = sub.add_parser(
        "requeue-refused",
        help="make articles failed by rate limits alone pending again (dry run by default)",
    )
    requeue.add_argument("--apply", action="store_true", help="actually re-queue them")
    requeue.set_defaults(func=cmd_requeue_refused)

    requeue_since = sub.add_parser(
        "requeue-failed-since",
        help="make articles whose analysis failed since a deploy pending again at zero attempts",
    )
    requeue_since.add_argument(
        "--since", default=STAGE1_COMMITTED_AT,
        help="ISO date and time of the deploy (default: when commit 981ca0f was made)",
    )
    requeue_since.add_argument("--dry-run", action="store_true", help="print the count and change nothing")
    requeue_since.set_defaults(func=cmd_requeue_failed_since)

    send = sub.add_parser("send", help="send alert emails")
    send.add_argument(
        "--kind",
        choices=("digest", "immediate", "both"),
        default="both",
        help="which kind to send",
    )
    send.set_defaults(func=cmd_send)

    test_email = sub.add_parser("test-email", help="send one real message to prove delivery works")
    test_email.add_argument("to", help="the address to send to")
    test_email.set_defaults(func=cmd_test_email)

    estimate = sub.add_parser(
        "estimate", help="work out what recent matches cost the users they matched"
    )
    estimate.add_argument("--limit", type=int, default=200, help="matches in this pass")
    estimate.add_argument("--show", type=int, default=10, help="how many results to print")
    estimate.set_defaults(func=cmd_estimate)

    preview = sub.add_parser("preview-email", help="write sample emails to files for proof-reading")
    preview.add_argument("--out", default="var/email-preview", help="where to write them")
    preview.set_defaults(func=cmd_preview_email)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

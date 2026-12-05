"""MarketGrind command line.

    python -m app.cli verify-sources [--write]
    python -m app.cli collect
    python -m app.cli test-groq
    python -m app.cli analyse [--limit N]
    python -m app.cli review [--limit N]

Kept on argparse rather than a CLI framework so the dependency list stays as
the brief specified it.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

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

    analyse = sub.add_parser("analyse", help="analyse pending articles with Groq")
    analyse.add_argument("--limit", type=int, default=40, help="articles in this pass")
    analyse.set_defaults(func=cmd_analyse)

    review = sub.add_parser(
        "review", help="print recently analysed articles, summaries and figures"
    )
    review.add_argument("--limit", type=int, default=15, help="how many to print")
    review.set_defaults(func=cmd_review)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

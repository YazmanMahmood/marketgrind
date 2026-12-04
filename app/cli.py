"""MarketGrind command line.

    python -m app.cli verify-sources [--write]
    python -m app.cli collect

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

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

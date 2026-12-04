"""The source verification run and its report.

This is what turns the brief's list of Pakistani publishers into a
`sources.yaml` that contains only things that have actually been fetched and
parsed. It visits every candidate domain, works out whether it has a usable
feed, and prints what it found and what it tried.

Domains are investigated in parallel but each individual domain is still
visited politely, one request at a time with a gap, because the throttle in
PoliteClient is per host. Running ten *different* newspapers at once is not
rude; running ten requests at one newspaper at once is.
"""

from __future__ import annotations

import datetime as dt
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

import yaml

from app.logging import get_logger
from app.models.enums import Category, Language, SourceMethod
from app.sources.candidates import CANDIDATES, NEEDS_DOMAIN, SECTION_HINTS
from app.sources.discovery import DomainReport, investigate
from app.sources.http import PoliteClient

log = get_logger("verify")

#: Tiers 1 and 2 start enabled, as the brief asks. The rest are written to the
#: file switched off, ready to be turned on gradually.
TIERS_ENABLED_BY_DEFAULT = frozenset({"1", "1b", "2"})

#: Official sources change slowly and are precious; news sites churn. Checking
#: a regulator every fifteen minutes would be impolite and pointless.
INTERVAL_BY_TIER = {"1": 120, "1b": 180, "2": 30, "3": 45, "3b": 120, "4": 360, "5": 360}


@dataclass
class Verified:
    """One candidate after investigation."""

    domain: str
    name: str
    tier: str
    category: Category
    credibility: int
    report: DomainReport

    @property
    def slug(self) -> str:
        return self.domain.replace(".", "-")

    @property
    def method(self) -> SourceMethod:
        return SourceMethod.RSS if self.report.feeds else SourceMethod.HTML


def verify_all(workers: int = 6, per_domain_delay: float = 2.0) -> list[Verified]:
    """Investigate every candidate. Returns one result per domain."""
    client = PoliteClient(per_domain_delay=per_domain_delay)
    results: list[Verified] = []

    def work(entry) -> Verified:
        domain, name, tier, category, credibility = entry
        try:
            report = investigate(domain, client, extra_candidates=SECTION_HINTS.get(domain))
        except Exception as exc:  # one domain must never end the run
            report = DomainReport(domain=domain, error=f"{type(exc).__name__}: {exc}"[:200])
        return Verified(domain, name, tier, category, credibility, report)

    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(work, entry): entry[0] for entry in CANDIDATES}
            for future in as_completed(futures):
                verified = future.result()
                results.append(verified)
                log.info(
                    "investigated",
                    extra={"domain": verified.domain, "verdict": verified.report.verdict},
                )
    finally:
        client.close()

    results.sort(key=lambda v: (v.tier, v.domain))
    return results


def build_yaml(results: list[Verified]) -> str:
    """Render verified results as sources.yaml.

    A source is only written with method: rss and enabled: true if a feed was
    fetched and parsed. Everything else is written disabled, with a note saying
    what was tried, so the next person does not repeat the investigation.
    """
    entries = []
    for item in results:
        report = item.report
        feed = report.best_feed
        language = Language.URDU if item.tier == "3b" else Language.ENGLISH

        enabled = bool(feed) and item.tier in TIERS_ENABLED_BY_DEFAULT
        # Urdu sources stay off until Groq's Urdu quality has been reviewed,
        # as the brief requires.
        if item.tier == "3b":
            enabled = False

        if feed:
            note = f"Feed {report.verdict}, found by {feed.found_by}, {feed.entries} entries."
        elif not report.robots_allows_us:
            note = "robots.txt disallows our user-agent. Not collected."
        elif report.error:
            note = f"Investigation error: {report.error}"
        else:
            tried = "; ".join(f"{url.split(item.domain)[-1] or '/'} -> {how}"
                              for url, how in report.tried[:6])
            note = f"No usable feed found. Tried: {tried}"

        entry = {
            "slug": item.slug,
            "name": item.name,
            "domain": item.domain,
            "tier": item.tier,
            "category": item.category.value,
            "language": language.value,
            "method": item.method.value,
            "feed_url": feed.url if feed else None,
            # report.domain is the host that actually answered, which may be
            # the www form when the bare domain refused to connect. The
            # `domain` field above stays the canonical bare name.
            "page_url": None if feed else f"https://{report.domain}/",
            "enabled": enabled,
            "credibility": item.credibility,
            "fetch_interval_minutes": INTERVAL_BY_TIER.get(item.tier, 120),
            "timeout_seconds": 30,
            "max_retries": 2,
            "polite_delay_seconds": max(3, int(report.crawl_delay or 0)),
            "notes": note,
        }
        entries.append(entry)

    header = (
        "# MarketGrind source list.\n"
        "#\n"
        "# Generated by: python -m app.cli verify-sources --write\n"
        f"# Last verified: {dt.datetime.now(dt.UTC).date().isoformat()}\n"
        "#\n"
        "# Every feed_url in this file was fetched and parsed during verification.\n"
        "# None of them is a guess. A source with feed_url: null had no usable feed\n"
        "# when it was checked -- the note says what was tried.\n"
        "#\n"
        "# Edit this file by hand freely; re-running verification rewrites it, so\n"
        "# keep notes you care about in the notes field.\n"
    )
    body = yaml.safe_dump(
        {"version": 1, "sources": entries}, sort_keys=False, allow_unicode=True, width=100
    )
    return header + body


def format_report(results: list[Verified]) -> str:
    """The plain-language report printed to the terminal."""
    lines: list[str] = []
    width = 30

    by_verdict: dict[str, list[Verified]] = {}
    for item in results:
        by_verdict.setdefault(item.report.verdict, []).append(item)

    working = by_verdict.get("rss", [])
    html_only = by_verdict.get("html-only", [])
    blocked = by_verdict.get("blocked-by-robots", [])
    unsupported = by_verdict.get("unsupported", []) + by_verdict.get("error", [])

    lines.append("=" * 78)
    lines.append("SOURCE VERIFICATION REPORT")
    lines.append(f"Run at {dt.datetime.now(dt.UTC).isoformat(timespec='seconds')} UTC")
    lines.append("=" * 78)
    lines.append("")
    lines.append(f"  {len(results)} domains checked")
    lines.append(f"  {len(working)} have a working feed")
    lines.append(f"  {len(html_only)} reachable but no feed found (would need HTML scraping)")
    lines.append(f"  {len(blocked)} blocked by robots.txt")
    lines.append(f"  {len(unsupported)} unreachable or unsupported")
    lines.append("")

    if working:
        lines.append("-" * 78)
        lines.append("WORKING FEEDS -- these go into sources.yaml")
        lines.append("-" * 78)
        for item in sorted(working, key=lambda v: (v.tier, v.domain)):
            feed = item.report.best_feed
            lines.append(f"  [tier {item.tier:<2}] {item.name[:width]:<{width}} {feed.entries:>3} items")
            lines.append(f"              {feed.url}")
            if feed.sample_titles:
                lines.append(f"              latest: {feed.sample_titles[0]}")
        lines.append("")

    if html_only:
        lines.append("-" * 78)
        lines.append("NO FEED FOUND -- reachable, but would need HTML scraping")
        lines.append("-" * 78)
        for item in sorted(html_only, key=lambda v: (v.tier, v.domain)):
            lines.append(f"  [tier {item.tier:<2}] {item.name[:width]:<{width}} {item.domain}")
            for url, how in item.report.tried[:4]:
                lines.append(f"              tried {url.split(item.domain)[-1] or '/'} -> {how}")
        lines.append("")

    if blocked:
        lines.append("-" * 78)
        lines.append("BLOCKED BY robots.txt -- we will not collect these")
        lines.append("-" * 78)
        for item in sorted(blocked, key=lambda v: (v.tier, v.domain)):
            lines.append(f"  [tier {item.tier:<2}] {item.name[:width]:<{width}} {item.domain}")
        lines.append("")

    if unsupported:
        lines.append("-" * 78)
        lines.append("UNREACHABLE OR UNSUPPORTED")
        lines.append("-" * 78)
        for item in sorted(unsupported, key=lambda v: (v.tier, v.domain)):
            detail = item.report.error or f"homepage HTTP {item.report.homepage_status}"
            lines.append(f"  [tier {item.tier:<2}] {item.name[:width]:<{width}} {detail}")
        lines.append("")

    if NEEDS_DOMAIN:
        lines.append("-" * 78)
        lines.append("AWAITING A DOMAIN FROM YOU -- named in the brief without one")
        lines.append("-" * 78)
        lines.append("  These were not guessed. Give me the web address and I will verify it.")
        for name, tier in NEEDS_DOMAIN:
            lines.append(f"  [tier {tier:<2}] {name}")
        lines.append("")

    return "\n".join(lines)

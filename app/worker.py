"""The background worker.

Runs in its own container. Everything on a schedule lives here: collecting
from sources, running analysis, sending the daily digest. Phase 0 registers
only the heartbeat, which is what proves the worker is alive.

Started by:  python -m app.worker
"""

from __future__ import annotations

import datetime as dt
import os
import signal
import sys
from pathlib import Path

from apscheduler.schedulers.blocking import BlockingScheduler

from app.config import get_settings
from app.db import check_connection
from app.logging import configure_logging, get_logger

settings = get_settings()
log = get_logger("worker")

# The worker touches this file every minute. Docker's healthcheck checks how
# old it is, which is a real liveness signal: a scheduler that has deadlocked
# stops writing it even though the process is still running. Phase 4 moves the
# same heartbeat into the database so the admin page can show it too.
HEARTBEAT_FILE = Path(os.environ.get("HEARTBEAT_FILE", "/tmp/marketgrind-worker-heartbeat"))
HEARTBEAT_INTERVAL_SECONDS = 60

# How often a collection pass runs. Each individual source has its own interval
# on top of this (a regulator every two hours, a newspaper every thirty
# minutes), so this is just how often we check whether anything is due.
# Read from COLLECT_INTERVAL_MINUTES in .env; the default is fifteen.
COLLECT_INTERVAL_MINUTES = settings.collect_interval_minutes

# How often article bodies are fetched. Between collection and analysis,
# because analysis holds back any article whose body is still on the way --
# spending a Groq call on a headline and then marking the article done is the
# exact failure extraction exists to end.
EXTRACT_INTERVAL_MINUTES = 5

# How often pending articles are sent to Groq. More often than collection, and
# in small batches, so that a burst of two hundred articles is worked through
# steadily instead of hitting Groq's rate limit in one go and failing most of
# the batch.
ANALYSE_INTERVAL_MINUTES = 5

# Articles per pass. Deliberately small: it caps how much of Groq's rate limit
# a single pass can consume, and the pass runs often enough that this is not a
# limit on throughput.
ANALYSE_BATCH_SIZE = 40

# Matching is cheap -- no network, no model -- so it runs often enough that a
# high-urgency article is rarely more than a few minutes from being emailed.
MATCH_INTERVAL_MINUTES = 5

# How many company-article pairs are read per pass. One Groq call each, so
# this is the main lever on what competitor intelligence costs.
COMPETITOR_BATCH_SIZE = 8
COMPETITOR_INTERVAL_MINUTES = 15

# How often high-urgency matches are emailed. Separate from matching so that
# a slow mail provider cannot hold up the matching pass.
IMMEDIATE_INTERVAL_MINUTES = 10

# One grounded Gemini request per watched company per run. Daily, because
# Google's index of a company's posts moves by the day, not the hour.

#: How often each watched company's own channels are read: homepage
#: notices, press feed, declared social accounts, PSX listing.
COMPANY_PAGES_INTERVAL_HOURS = 24

# How often cost estimates are worked out for new matches. Nothing depends on
# this for correctness -- opening an alert computes the estimate anyway -- so
# it exists only to make sure the figure is already there when the page loads
# rather than being calculated while somebody waits.
ESTIMATE_INTERVAL_MINUTES = 5

# How late a run may be and still run. APScheduler's default is one second:
# a job whose moment passes while the worker is busy with another, or while
# the container is being restarted, is not run late -- it is skipped, and
# the next chance is one interval away. For a five-minute job that is a
# nuisance; for a daily job it is a day with no results and nothing in the
# log but a line saying the run was missed. Five minutes is
# long enough to ride out a restart and short enough that a run which
# happens is still the run that was scheduled.
MISFIRE_GRACE_SECONDS = 300


def heartbeat() -> None:
    HEARTBEAT_FILE.write_text(dt.datetime.now(dt.UTC).isoformat(), encoding="utf-8")
    log.debug("heartbeat")


def collect() -> None:
    """Fetch every source that is due, and record the run.

    Wrapped so that a failure inside collection -- a database blip, a bug --
    is logged and the scheduler carries on. An exception escaping a job would
    leave the worker alive but silently no longer collecting.
    """
    from app.db import session_scope
    from app.models.monitoring import JobRun

    started = dt.datetime.now(dt.UTC)
    try:
        from app.sources.collector import run_collection, sync_sources

        with session_scope() as db:
            sync_sources(db)
        with session_scope() as db:
            stats = run_collection(db)
        # A run in which every source failed is not a run that went well,
        # whatever the loop thought of it. The health page reads this flag.
        every_source_failed = stats.sources_attempted > 0 and stats.sources_ok == 0
        with session_scope() as db:
            db.add(
                JobRun(
                    job_id="collect",
                    started_at=started,
                    finished_at=dt.datetime.now(dt.UTC),
                    ok=not every_source_failed,
                    items_processed=stats.items_new,
                    error=(
                        f"all {stats.sources_attempted} sources failed"
                        if every_source_failed
                        else None
                    ),
                )
            )
    except Exception as exc:
        log.error("collection job failed", extra={"detail": f"{type(exc).__name__}: {exc}"[:300]})
        try:
            with session_scope() as db:
                db.add(
                    JobRun(
                        job_id="collect",
                        started_at=started,
                        finished_at=dt.datetime.now(dt.UTC),
                        ok=False,
                        error=f"{type(exc).__name__}: {exc}"[:1000],
                    )
                )
        except Exception:
            # The database is the thing that is broken. The stdout log above
            # is the record; do not mask it with a second failure.
            pass


def analyse() -> None:
    """Send the next batch of pending articles to Groq.

    Wrapped exactly as collection is: an exception escaping here would leave
    the worker alive and apparently healthy while quietly analysing nothing.

    A missing API key is not treated as a job failure. It is a deployment that
    has not been finished, it will not fix itself by the next run, and logging
    it as an error every five minutes would bury real failures.
    """
    from app.analysis.groq_client import GroqNotConfigured
    from app.db import session_scope
    from app.models.monitoring import JobRun

    started = dt.datetime.now(dt.UTC)
    try:
        from app.analysis import rules
        from app.analysis.pipeline import run_analysis

        # The formulaic reports first, by rule: free, exact, and still
        # there when both model providers are out of quota for the day
        # (see app/analysis/rules.py). In its own try, so that a bug in a
        # rule does not also cancel the model pass that follows it.
        try:
            with session_scope() as db:
                rules.run(db)
        except Exception as exc:
            log.error("rule pass failed", extra={"detail": f"{type(exc).__name__}: {exc}"[:300]})
        with session_scope() as db:
            stats = run_analysis(db, limit=ANALYSE_BATCH_SIZE)
        with session_scope() as db:
            db.add(
                JobRun(
                    job_id="analyse",
                    started_at=started,
                    finished_at=dt.datetime.now(dt.UTC),
                    ok=True,
                    items_processed=stats.analysed,
                )
            )
    except GroqNotConfigured as exc:
        log.warning("analysis skipped", extra={"detail": str(exc)[:200]})
    except Exception as exc:
        log.error("analysis job failed", extra={"detail": f"{type(exc).__name__}: {exc}"[:300]})
        try:
            with session_scope() as db:
                db.add(
                    JobRun(
                        job_id="analyse",
                        started_at=started,
                        finished_at=dt.datetime.now(dt.UTC),
                        ok=False,
                        error=f"{type(exc).__name__}: {exc}"[:1000],
                    )
                )
        except Exception:
            pass


def extract_bodies() -> None:
    """Fetch the article behind each new headline.

    An RSS feed gives a link, not an article, and the figures a business needs
    are in the body. Capped per run and per source, and every request goes
    through the polite client -- see app/sources/extract.py for why the budget
    is the point rather than the throughput.
    """
    from app.sources.extract import run_extraction

    _job("extract", lambda db: run_extraction(db).stored)


def _job(job_id: str, work, not_configured: tuple[type[BaseException], ...] = ()) -> None:
    """Run one scheduled job, record it, and never let it escape.

    Every job in this file goes through here. An exception reaching APScheduler
    would leave the worker alive and apparently healthy while quietly doing
    nothing, which is the failure that takes longest to notice.

    `not_configured` names the exceptions that mean "this deployment was not
    finished" -- no API key, no sender address -- rather than "this run went
    wrong". Those are logged as a warning and recorded nowhere: they will not
    fix themselves by the next run, and a failed JobRun every ten minutes
    would bury the real failures on the health page. The catch has to be in
    here, because the `except Exception` below would otherwise take it first;
    the send jobs used to wrap this function in their own `except EmailError`,
    which never ran.
    """
    from app.db import session_scope
    from app.models.monitoring import JobRun

    started = dt.datetime.now(dt.UTC)
    try:
        with session_scope() as db:
            processed = work(db)
        with session_scope() as db:
            db.add(
                JobRun(
                    job_id=job_id,
                    started_at=started,
                    finished_at=dt.datetime.now(dt.UTC),
                    ok=True,
                    items_processed=processed or 0,
                )
            )
    except not_configured as exc:
        log.warning(f"{job_id} skipped", extra={"detail": str(exc)[:200]})
    except Exception as exc:
        log.error(
            f"{job_id} job failed",
            extra={"detail": f"{type(exc).__name__}: {exc}"[:300]},
        )
        try:
            with session_scope() as db:
                db.add(
                    JobRun(
                        job_id=job_id,
                        started_at=started,
                        finished_at=dt.datetime.now(dt.UTC),
                        ok=False,
                        error=f"{type(exc).__name__}: {exc}"[:1000],
                    )
                )
        except Exception:
            pass


def match_articles() -> None:
    """Work out which users each newly analysed article concerns."""
    from app.alerts.matching import run_matching

    _job("match", lambda db: run_matching(db).matches_created)


def estimate_impact() -> None:
    """Work out what recent matches cost the users they matched.

    Runs after matching and before the immediate alerts, so an urgent article
    has its estimate ready by the time the email goes out.
    """
    from app.impact.engine import run_estimates

    _job("estimate", run_estimates)


def read_competitors() -> None:
    """Read what articles said the companies a user watches have done.

    After analysis, because it needs the article body and the company names
    the model pulled out of it. Capped per pass: this is a Groq call per
    company per article, and the free tier is 8,000 tokens a minute.
    """
    from app.competitors.discovery import fill_missing_websites
    from app.competitors.timeline import refresh

    def work(db) -> int:
        # The homepages first, because the notices, newsroom and social
        # readers all start from one, and a company the reader typed during
        # onboarding arrives without it (see `fill_missing_websites`).
        fill_missing_websites(db)
        return refresh(db, limit=COMPETITOR_BATCH_SIZE)

    _job("competitors", work)


def company_pages() -> None:
    """Read what every watched company publishes about itself.

    Homepages, PSX listings, press feeds, declared social accounts and the
    notices on their own site. All of it existed as CLI commands that no
    deployment ran; see app/competitors/passes.py. Daily, because a company
    posts to its own channels a few times a month and the fetches are
    against other people's servers.
    """
    from app.competitors.passes import refresh_company_pages

    _job("company_pages", lambda db: refresh_company_pages(db).total)


def detect_incidents() -> None:
    """Is anything broken: a source failing for a day, the day's model
    allowance spent, the worker itself silent. Written to the incidents
    table once per condition and cleared when it ends."""
    from app.incidents import run

    _job("detect_incidents", lambda db: len(run(db).opened))


def implications() -> None:
    """Why the stories that reached somebody matter to their kind of
    business. One call per (story, segment); capped per pass."""
    from app.analysis.implications import run

    _job("implications", lambda db: run(db))


def verify_companies() -> None:
    """Weekly: is each watched company's site still up, still theirs, and
    when was the company last in the news. Flags, never removals."""
    from app.competitors.verification import run

    _job("verify_companies", lambda db: run(db).checked)


def send_immediate() -> None:
    """Email high-urgency matches at once.

    A missing or misconfigured email provider is logged as a warning rather
    than a job failure: it is a deployment that was not finished, it will not
    fix itself by the next run, and an error every ten minutes would bury the
    real failures.
    """
    from app.alerts.send import run_immediate_alerts
    from app.email import EmailError

    _job(
        "send_immediate",
        lambda db: run_immediate_alerts(db).sent,
        not_configured=(EmailError,),
    )


def price_watches() -> None:
    """Fire the price watches a newly verified figure crossed."""
    from app.users.price_watches import check_all

    _job("price_watches", lambda db: len(check_all(db)))


def city_price_tables() -> None:
    """The newest SPI release's city-by-city prices, once per release."""
    from app.city_prices import collect

    _job("city_prices", collect)


def tender_register() -> None:
    """New open tenders from official registers."""
    from app.tenders import collect

    _job("tenders", collect)


def tender_alerts() -> None:
    """New matching tenders, and reminders 7 and 2 days before closing."""
    from app.tenders import run

    _job("tender_alerts", run)


def regulation_register() -> None:
    """New official regulations and the dates they take effect."""
    from app.regulations import collect

    _job("regulations", collect)


def telegram_links() -> None:
    """Link readers who sent the bot their one-time code. Idle without a token."""
    from app.alerts.telegram import configured, poll_links

    if configured():
        _job("telegram_links", poll_links)


def weekly_briefs() -> None:
    """Send the weekly brief to readers whose Monday digest hour is now."""
    from app.users.weekly_brief import send_due

    _job("weekly_briefs", send_due)


def prune_logs() -> None:
    """Once a night: drop the operational rows nobody will read again."""
    from app.maintenance import prune

    _job("prune", prune)


def send_digests() -> None:
    """Send the daily digest to whoever asked for this hour.

    Runs every hour on the hour, and each run picks the users whose chosen
    hour it is -- rather than one job per hour, which would be twenty-four
    almost identical schedule entries.
    """
    from app.alerts.send import run_digests
    from app.email import EmailError

    _job("send_digest", lambda db: run_digests(db).sent, not_configured=(EmailError,))


def build_scheduler() -> BlockingScheduler:
    scheduler = BlockingScheduler(
        timezone=settings.tz,
        # The default for every job below. The digest sets its own, longer
        # one, because an hour late is still that morning.
        job_defaults={"misfire_grace_time": MISFIRE_GRACE_SECONDS},
    )
    scheduler.add_job(
        heartbeat,
        trigger="interval",
        seconds=HEARTBEAT_INTERVAL_SECONDS,
        id="heartbeat",
        name="Worker heartbeat",
        # If the machine was asleep and three runs were missed, run once and
        # move on rather than firing three times in a row.
        coalesce=True,
        max_instances=1,
        next_run_time=dt.datetime.now(settings.tz),
    )
    scheduler.add_job(
        collect,
        trigger="interval",
        minutes=COLLECT_INTERVAL_MINUTES,
        id="collect",
        name="Collect sources",
        coalesce=True,
        # Never two collection runs at once: they would fight over the same
        # sources and double the load we put on publishers.
        max_instances=1,
        # Start one minute in, so a restart does not immediately hammer every
        # source before the database connection has settled.
        next_run_time=dt.datetime.now(settings.tz) + dt.timedelta(minutes=1),
    )
    scheduler.add_job(
        analyse,
        trigger="interval",
        minutes=ANALYSE_INTERVAL_MINUTES,
        id="analyse",
        name="Analyse pending articles",
        coalesce=True,
        # Two passes at once would send the same articles to Groq twice and
        # pay for both.
        max_instances=1,
        # After the first collection, so there is something to analyse.
        next_run_time=dt.datetime.now(settings.tz) + dt.timedelta(minutes=3),
    )
    scheduler.add_job(
        extract_bodies,
        trigger="interval",
        minutes=EXTRACT_INTERVAL_MINUTES,
        id="extract",
        name="Fetch article bodies",
        coalesce=True,
        # Never two at once: the per-source budget is counted within a pass,
        # and two passes would quietly double what we take from a publisher.
        max_instances=1,
        # After the first collection, so there are headlines to follow.
        next_run_time=dt.datetime.now(settings.tz) + dt.timedelta(minutes=2),
    )
    scheduler.add_job(
        match_articles,
        trigger="interval",
        minutes=MATCH_INTERVAL_MINUTES,
        id="match",
        name="Match articles to users",
        coalesce=True,
        max_instances=1,
        next_run_time=dt.datetime.now(settings.tz) + dt.timedelta(minutes=4),
    )
    scheduler.add_job(
        estimate_impact,
        trigger="interval",
        minutes=ESTIMATE_INTERVAL_MINUTES,
        id="estimate",
        name="Estimate business impact",
        coalesce=True,
        max_instances=1,
        # After matching: there is nothing to estimate until something has
        # matched somebody.
        next_run_time=dt.datetime.now(settings.tz) + dt.timedelta(minutes=5),
    )
    scheduler.add_job(
        read_competitors,
        trigger="interval",
        minutes=COMPETITOR_INTERVAL_MINUTES,
        id="competitors",
        name="Read competitor developments",
        coalesce=True,
        max_instances=1,
        # Well after analysis: there is nothing to read until articles have
        # been analysed and their companies extracted.
        next_run_time=dt.datetime.now(settings.tz) + dt.timedelta(minutes=8),
    )
    scheduler.add_job(
        company_pages,
        trigger="interval",
        hours=COMPANY_PAGES_INTERVAL_HOURS,
        id="company_pages",
        name="Read what watched companies publish about themselves",
        coalesce=True,
        max_instances=1,
        # Soon after start, so a fresh deployment's competitors page fills
        # in within the quarter hour, then daily.
        next_run_time=dt.datetime.now(settings.tz) + dt.timedelta(minutes=10),
    )
    scheduler.add_job(
        send_immediate,
        trigger="interval",
        minutes=IMMEDIATE_INTERVAL_MINUTES,
        id="send_immediate",
        name="Send high-urgency alerts",
        coalesce=True,
        max_instances=1,
        next_run_time=dt.datetime.now(settings.tz) + dt.timedelta(minutes=6),
    )
    scheduler.add_job(
        send_digests,
        trigger="cron",
        minute=0,
        id="send_digest",
        name="Send daily digests",
        coalesce=True,
        max_instances=1,
        # Someone who asked for 8 am and whose digest was built at 8:59 has
        # still had it that morning. An hour late is not worth sending twice.
        misfire_grace_time=1800,
    )
    scheduler.add_job(
        detect_incidents,
        trigger="interval",
        minutes=10,
        id="detect_incidents",
        name="Detect incidents",
        coalesce=True,
        max_instances=1,
        next_run_time=dt.datetime.now(settings.tz) + dt.timedelta(minutes=12),
    )
    scheduler.add_job(
        implications,
        trigger="interval",
        minutes=ANALYSE_INTERVAL_MINUTES,
        id="implications",
        name="Write why each story matters to each kind of business",
        coalesce=True,
        max_instances=1,
        # After matching: a reading is owed only to a story that reached
        # somebody, and nothing has reached anybody until the matcher ran.
        next_run_time=dt.datetime.now(settings.tz) + dt.timedelta(minutes=7),
    )
    scheduler.add_job(
        verify_companies,
        trigger="cron",
        day_of_week="sun",
        hour=4,
        minute=30,
        id="verify_companies",
        name="Check watched companies' websites and last mentions",
        coalesce=True,
        max_instances=1,
        # A weekly job missed by a restart should still run that day.
        misfire_grace_time=6 * 3600,
    )
    scheduler.add_job(
        price_watches,
        trigger="interval",
        minutes=30,
        id="price_watches",
        name="Fire price watches crossed by new figures",
        coalesce=True,
        max_instances=1,
        next_run_time=dt.datetime.now(settings.tz) + dt.timedelta(minutes=9),
    )
    scheduler.add_job(
        city_price_tables,
        trigger="cron",
        hour="9,21",
        minute=15,
        id="city_prices",
        name="Read city prices from the newest SPI release",
        coalesce=True,
        max_instances=1,
    )
    scheduler.add_job(
        tender_register,
        trigger="interval",
        hours=6,
        id="tenders",
        name="Read new open tenders",
        coalesce=True,
        max_instances=1,
    )
    scheduler.add_job(
        tender_alerts,
        trigger="cron",
        minute=40,
        id="tender_alerts",
        name="Alert matching tenders and remind before closing",
        coalesce=True,
        max_instances=1,
    )
    scheduler.add_job(
        regulation_register,
        trigger="cron",
        hour=6,
        minute=20,
        id="regulations",
        name="Read new official regulations",
        coalesce=True,
        max_instances=1,
    )
    scheduler.add_job(
        telegram_links,
        trigger="interval",
        minutes=1,
        id="telegram_links",
        name="Link Telegram chats that sent their code",
        coalesce=True,
        max_instances=1,
    )
    scheduler.add_job(
        weekly_briefs,
        trigger="cron",
        minute=5,
        id="weekly_briefs",
        name="Send weekly briefs at each reader's Monday digest hour",
        coalesce=True,
        max_instances=1,
        misfire_grace_time=1800,
    )
    scheduler.add_job(
        prune_logs,
        trigger="cron",
        hour=3,
        minute=30,
        id="prune",
        name="Prune operational logs",
        coalesce=True,
        max_instances=1,
        misfire_grace_time=3600,
    )
    # Phase 9 adds: detect_incidents.
    return scheduler


def main() -> int:
    configure_logging()
    log.info("worker starting", extra={"timezone": settings.timezone})

    ok, error = check_connection()
    if not ok:
        log.error("database unreachable at startup", extra={"db_error": error})

    scheduler = build_scheduler()

    def shutdown(signum, _frame):
        log.info("worker stopping", extra={"signal": signal.Signals(signum).name})
        scheduler.shutdown(wait=False)

    # Without these, `docker compose down` waits the full 10 second timeout and
    # then kills the container, and any job in flight dies mid-write.
    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)

    jobs = ", ".join(job.id for job in scheduler.get_jobs()) or "none"
    log.info("scheduler ready", extra={"jobs": jobs})
    scheduler.start()
    return 0


if __name__ == "__main__":
    sys.exit(main())

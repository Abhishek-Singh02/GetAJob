"""APScheduler jobs: scrape twice a day, track inbox every 10 min, follow-ups daily."""

from __future__ import annotations

import logging

from apscheduler.schedulers.background import BackgroundScheduler

from backend.app.config import config_yaml
from backend.app.db import SessionLocal
from backend.app.services import tracker
from backend.app.services.scraper import execute_run, create_run, scrape_in_progress

logger = logging.getLogger(__name__)

_scheduler: BackgroundScheduler | None = None


def _run_scrape() -> None:
    """Scheduled scrape. Recorded as a ScrapeRun so the web app can show it."""
    if scrape_in_progress():
        logger.info("Skipping scheduled scrape: a scrape is already running")
        return

    scraping = config_yaml.get("scraping") or {}
    portals_enabled = bool((scraping.get("portals") or {}).get("enabled", True))
    sources_enabled = bool((scraping.get("company_sources") or {}).get("enabled", True))
    max_sources = (scraping.get("company_sources") or {}).get("max_per_run")

    run = create_run(trigger="scheduler")
    try:
        execute_run(
            run.id,
            include_portals=portals_enabled,
            include_sources=sources_enabled,
            max_sources=max_sources,
        )
    except Exception as e:  # noqa: BLE001
        logger.error("Scheduled scrape failed: %s", e)


def _run_tracker() -> None:
    db = SessionLocal()
    try:
        for label in ("A", "B"):
            try:
                tracker.poll_account(db, label)
            except Exception as e:  # noqa: BLE001
                logger.error("Tracker poll failed for account %s: %s", label, e)
    finally:
        db.close()


def _run_followups() -> None:
    db = SessionLocal()
    try:
        created = tracker.enqueue_followups(db)
        if created:
            logger.info("Enqueued %d follow-up emails", created)
    finally:
        db.close()


def start_scheduler() -> BackgroundScheduler:
    global _scheduler
    if _scheduler:
        return _scheduler
    scheduler = BackgroundScheduler(timezone="Asia/Kolkata")
    scheduler.add_job(_run_scrape, "cron", hour="8,18", id="scrape", replace_existing=True)
    scheduler.add_job(_run_tracker, "interval", minutes=10, id="tracker", replace_existing=True)
    scheduler.add_job(_run_followups, "cron", hour=9, id="followups", replace_existing=True)
    scheduler.start()
    _scheduler = scheduler
    logger.info("Scheduler started.")
    return scheduler


def shutdown_scheduler() -> None:
    global _scheduler
    if _scheduler:
        _scheduler.shutdown(wait=False)
        _scheduler = None

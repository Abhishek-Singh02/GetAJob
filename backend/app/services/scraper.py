import logging
import random
import time

import pandas as pd
from jobspy import scrape_jobs
from sqlalchemy.orm import Session

from backend.app.db import SessionLocal
from backend.app.models import Job, JobStatus

logger = logging.getLogger(__name__)


def compute_dedupe_hash(title: str, company: str, location: str) -> str:
    parts = [str(p or "").lower().strip() for p in (title, company, location)]
    return "-".join(part.replace(" ", "") for part in parts)


def _get(row, key, default=None):
    try:
        val = row.get(key)
    except Exception:  # noqa: BLE001
        return default
    if val is None:
        return default
    try:
        if pd.isna(val):
            return default
    except (TypeError, ValueError):
        pass
    return val


def _store_row(db: Session, row) -> bool:
    job_url = _get(row, "job_url")
    if not job_url:
        return False

    title = _get(row, "title")
    company = _get(row, "company")
    location = _get(row, "location")
    dedupe_hash = compute_dedupe_hash(title, company, location)

    exists = (
        db.query(Job.id)
        .filter((Job.job_url == job_url) | (Job.dedupe_hash == dedupe_hash))
        .first()
    )
    if exists:
        return False

    db.add(
        Job(
            source=str(_get(row, "site", "unknown")),
            job_url=str(job_url),
            dedupe_hash=dedupe_hash,
            title=title,
            company_name=company,
            location=location,
            is_remote=bool(_get(row, "is_remote", False)),
            description=_get(row, "description"),
            date_posted=_get(row, "date_posted"),
            salary_min=_get(row, "salary_min"),
            salary_max=_get(row, "salary_max"),
            status=JobStatus.NEW,
        )
    )
    try:
        db.flush()
    except Exception:  # noqa: BLE001  (concurrent insert / unique clash)
        db.rollback()
        return False
    return True


def scrape_and_store(
    name: str,
    terms: list[str],
    locations: list[str],
    sites: list[str],
    hours_old: int,
    results_wanted: int,
    country_indeed: str,
    sleep_range: tuple[int, int] = (3, 8),
) -> dict:
    """
    Scrape each site independently. A single site failing never aborts the run.
    Returns per-site counts and total inserted.
    """
    db: Session = SessionLocal()
    stats = {"inserted": 0, "sites": {}, "errors": {}}
    try:
        search_term = " OR ".join(terms)
        location = locations[0] if locations else None

        for idx, site in enumerate(sites):
            if idx > 0:
                time.sleep(random.uniform(*sleep_range))
            try:
                df = scrape_jobs(
                    site_name=[site],
                    search_term=search_term,
                    location=location,
                    results_wanted=results_wanted,
                    hours_old=hours_old,
                    country_indeed=country_indeed,
                )
            except Exception as e:  # noqa: BLE001
                logger.warning("Scrape failed for %s: %s", site, e)
                stats["errors"][site] = str(e)
                continue

            inserted = 0
            if df is not None and len(df) > 0:
                for _, row in df.iterrows():
                    if _store_row(db, row):
                        inserted += 1
            db.commit()
            stats["sites"][site] = inserted
            stats["inserted"] += inserted
            logger.info("Site %s: inserted %d new jobs", site, inserted)

        return stats
    finally:
        db.close()

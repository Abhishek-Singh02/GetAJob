import logging
import random
import threading
import time
from datetime import datetime, timezone

import pandas as pd
from jobspy import scrape_jobs
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.db import SessionLocal
from backend.app.models import (
    Company,
    Job,
    JobStatus,
    ScrapeRun,
    ScrapeSource,
    ScrapeSourceStatus,
)
from backend.app.services import job_sources

logger = logging.getLogger(__name__)

_RUN_LOCK = threading.Lock()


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


def _store_row(
    db: Session,
    row,
    source_id: int | None = None,
    company_id: int | None = None,
) -> bool:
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
            company_id=company_id,
            location=location,
            is_remote=bool(_get(row, "is_remote", False)),
            description=_get(row, "description"),
            date_posted=_get(row, "date_posted"),
            salary_min=_get(row, "salary_min"),
            salary_max=_get(row, "salary_max"),
            scrape_source_id=source_id,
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


# ---------------------------------------------------------------------------
# Company / ATS sources
# ---------------------------------------------------------------------------
def _resolve_company_id(db: Session, source: ScrapeSource, job_company: str) -> int | None:
    if source.company_id:
        return source.company_id
    if not job_company:
        return None
    company = (
        db.query(Company)
        .filter(func.lower(Company.name) == job_company.strip().lower())
        .first()
    )
    if company:
        return company.id
    return None


def scrape_source(db: Session, source: ScrapeSource, timeout: float = 12.0) -> dict:
    """Fetch one configured source and store its jobs. Never raises."""
    started = time.monotonic()
    found = 0
    inserted = 0
    error: str | None = None

    try:
        jobs = job_sources.fetch_jobs(source.url, source.provider or None)
        found = len(jobs)
        for job in jobs:
            row = job.as_row()
            company_id = _resolve_company_id(db, source, job.company)
            if _store_row(db, row, source_id=source.id, company_id=company_id):
                inserted += 1
        db.commit()
        status = ScrapeSourceStatus.OK.value
    except Exception as e:  # noqa: BLE001
        logger.warning("Source %s failed: %s", source.name, e)
        error = str(e)[:500]
        status = ScrapeSourceStatus.ERROR.value
        db.rollback()

    source.last_run_at = datetime.now(timezone.utc)
    source.last_status = status
    source.last_error = error
    source.last_inserted = inserted
    source.jobs_found = found
    source.jobs_inserted = inserted
    source.total_inserted = (source.total_inserted or 0) + inserted
    source.status = status
    db.commit()

    return {
        "source_id": source.id,
        "name": source.name,
        "kind": source.kind,
        "provider": source.provider,
        "found": found,
        "inserted": inserted,
        "status": status,
        "error": error,
        "duration_seconds": round(time.monotonic() - started, 2),
    }


def discover_sources_for_company(company: Company, timeout: float = 10.0) -> list[dict]:
    return job_sources.discover_sources(company.domain or "", company.name or "", timeout=timeout)


def refresh_sources(db: Session, limit: int = 25, timeout: float = 10.0) -> dict:
    """
    Probe company domains and register the ATS/career pages we find.
    Existing sources are kept and refreshed, not duplicated.
    """
    companies = (
        db.query(Company)
        .filter(Company.domain.isnot(None), Company.domain != "")
        .order_by(Company.id)
        .limit(limit)
        .all()
    )
    added = 0
    refreshed = 0
    errors: dict[str, str] = {}

    for company in companies:
        try:
            found = discover_sources_for_company(company, timeout=timeout)
        except Exception as e:  # noqa: BLE001
            errors[company.name or str(company.id)] = str(e)
            continue

        for spec in found:
            existing = db.query(ScrapeSource).filter(ScrapeSource.name == spec["name"]).first()
            if existing:
                existing.url = spec["url"]
                existing.kind = spec["kind"]
                existing.provider = spec["provider"]
                existing.company_id = company.id
                refreshed += 1
                continue
            db.add(
                ScrapeSource(
                    kind=spec["kind"],
                    provider=spec["provider"],
                    name=spec["name"],
                    url=spec["url"],
                    company_id=company.id,
                    enabled=True,
                    status=ScrapeSourceStatus.PENDING.value,
                )
            )
            added += 1
    db.commit()
    return {"added": added, "refreshed": refreshed, "scanned": len(companies), "errors": errors}


def import_sources(db: Session, specs: list[dict], company_id: int | None = None) -> dict:
    """Add sources given as {"name", "url", "kind", "provider"} dicts."""
    added = 0
    skipped = 0
    seen: set[str] = set()
    for spec in specs:
        name = (spec.get("name") or spec.get("url") or "").strip()
        url = (spec.get("url") or "").strip()
        if not name or not url:
            skipped += 1
            continue
        if name in seen:
            skipped += 1
            continue
        if db.query(ScrapeSource).filter(ScrapeSource.name == name).first():
            skipped += 1
            continue
        seen.add(name)
        detected = job_sources.detect_provider(url)
        kind = spec.get("kind") or ("ats" if detected else "career_page")
        db.add(
            ScrapeSource(
                kind=kind,
                provider=spec.get("provider") or detected or "generic",
                name=name,
                url=url,
                company_id=spec.get("company_id") or company_id,
                enabled=spec.get("enabled", True),
                status=ScrapeSourceStatus.PENDING.value,
                notes=spec.get("notes"),
            )
        )
        added += 1
    db.commit()
    return {"added": added, "skipped": skipped}


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------
def scrape_status(db: Session) -> dict:
    """Everything the web app needs to show scraper state."""
    last_run = db.query(ScrapeRun).order_by(ScrapeRun.id.desc()).first()
    active = (
        db.query(ScrapeRun)
        .filter(ScrapeRun.status == "running")
        .order_by(ScrapeRun.id.desc())
        .first()
    )
    total_sources = db.query(func.count(ScrapeSource.id)).scalar() or 0
    enabled_sources = (
        db.query(func.count(ScrapeSource.id)).filter(ScrapeSource.enabled.is_(True)).scalar() or 0
    )
    by_kind: dict[str, int] = {}
    for kind, count in db.query(ScrapeSource.kind, func.count(ScrapeSource.id)).group_by(
        ScrapeSource.kind
    ).all():
        by_kind[str(kind)] = count

    jobs_total = db.query(func.count(Job.id)).scalar() or 0
    jobs_new = (
        db.query(func.count(Job.id)).filter(Job.status == JobStatus.NEW).scalar() or 0
    )
    jobs_today = (
        db.query(func.count(Job.id))
        .filter(Job.created_at >= datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0))
        .scalar()
        or 0
    )

    return {
        "running": active is not None,
        "active_run_id": active.id if active else None,
        "last_run": _run_dict(last_run) if last_run else None,
        "sources": {
            "total": total_sources,
            "enabled": enabled_sources,
            "by_kind": by_kind,
        },
        "jobs": {
            "total": jobs_total,
            "new": jobs_new,
            "today": jobs_today,
        },
        "runs": {
            "total": db.query(func.count(ScrapeRun.id)).scalar() or 0,
            "failed": (
                db.query(func.count(ScrapeRun.id)).filter(ScrapeRun.status == "failed").scalar() or 0
            ),
        },
    }


def _run_dict(run: ScrapeRun) -> dict:
    return {
        "id": run.id,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "ended_at": run.ended_at.isoformat() if run.ended_at else None,
        "status": run.status,
        "trigger": run.trigger,
        "inserted": run.inserted or 0,
        "found": run.found or 0,
        "sources_ok": run.sources_ok or 0,
        "sources_failed": run.sources_failed or 0,
        "duration_seconds": run.duration_seconds,
        "detail": run.detail,
        "error": run.error,
    }


def list_runs(db: Session, limit: int = 20) -> list[dict]:
    runs = db.query(ScrapeRun).order_by(ScrapeRun.id.desc()).limit(limit).all()
    return [_run_dict(run) for run in runs]


def run_scrape(
    trigger: str = "manual",
    include_portals: bool = True,
    include_sources: bool = True,
    max_sources: int | None = None,
) -> dict:
    """
    Execute a full scrape: job portals + enabled ATS/career-page sources.
    Returns the run summary. Safe to call from the scheduler or a thread.
    """
    run = create_run(trigger=trigger)
    return execute_run(
        run.id,
        include_portals=include_portals,
        include_sources=include_sources,
        max_sources=max_sources,
    )


def scrape_in_progress() -> bool:
    return _RUN_LOCK.locked()


def create_run(trigger: str = "manual") -> ScrapeRun:
    """Create a run row in 'running' state without doing any work yet."""
    db: Session = SessionLocal()
    try:
        run = ScrapeRun(status="running", trigger=trigger)
        db.add(run)
        db.commit()
        db.refresh(run)
        return run
    finally:
        db.close()


def execute_run(
    run_id: int,
    include_portals: bool = True,
    include_sources: bool = True,
    max_sources: int | None = None,
) -> dict:
    """Run the work for an existing run row and record the outcome."""
    from backend.app.config import config_yaml

    if not _RUN_LOCK.acquire(blocking=False):
        raise RuntimeError("A scrape is already running")

    db: Session = SessionLocal()
    started_at = datetime.now(timezone.utc)
    run = db.get(ScrapeRun, run_id)
    if run is None:
        db.close()
        _RUN_LOCK.release()
        raise RuntimeError(f"Scrape run {run_id} not found")

    detail: dict = {"portals": {}, "sources": [], "errors": {}}
    inserted = 0
    found = 0
    sources_ok = 0
    sources_failed = 0
    error: str | None = None

    try:
        scraping = config_yaml.get("scraping") or {}
        delay = float(scraping.get("request_delay_seconds", 0) or 0)

        if include_portals:
            profiles = config_yaml.get("search_profiles", [])
            for profile in profiles:
                try:
                    stats = scrape_and_store(
                        name=profile["name"],
                        terms=profile["terms"],
                        locations=profile.get("locations", []),
                        sites=profile.get("sites", []),
                        hours_old=profile.get("hours_old", 72),
                        results_wanted=profile.get("results_wanted", 50),
                        country_indeed=profile.get("country_indeed", "India"),
                    )
                except Exception as e:  # noqa: BLE001
                    logger.error("Portal scrape failed for %s: %s", profile.get("name"), e)
                    detail["errors"][profile.get("name", "profile")] = str(e)
                    continue
                detail["portals"][profile["name"]] = stats
                inserted += stats["inserted"]
                found += sum(stats["sites"].values())
                for site, message in stats["errors"].items():
                    detail["errors"][site] = message

        if include_sources:
            query = db.query(ScrapeSource).filter(ScrapeSource.enabled.is_(True))
            if max_sources:
                query = query.order_by(
                    ScrapeSource.last_run_at.is_(None).desc(), ScrapeSource.id
                ).limit(max_sources)
            else:
                query = query.order_by(ScrapeSource.last_run_at.is_(None).desc(), ScrapeSource.id)
            sources = query.all()
            timeout = float(scraping.get("timeout_seconds", 12) or 12)
            for source in sources:
                result = scrape_source(db, source, timeout=timeout)
                detail["sources"].append(result)
                found += result["found"]
                inserted += result["inserted"]
                if result["status"] == "ok":
                    sources_ok += 1
                else:
                    sources_failed += 1
                if delay:
                    time.sleep(delay)

        run.status = "completed"
    except Exception as e:  # noqa: BLE001
        logger.exception("Scrape run failed")
        error = str(e)
        run.status = "failed"
    finally:
        run.ended_at = datetime.now(timezone.utc)
        run.inserted = inserted
        run.found = found
        run.sources_ok = sources_ok
        run.sources_failed = sources_failed
        run.duration_seconds = round((run.ended_at - started_at).total_seconds(), 2)
        run.detail = detail
        run.error = error
        db.commit()
        db.refresh(run)
        summary = _run_dict(run)
        db.close()
        _RUN_LOCK.release()

    return summary

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pandas as pd
from jobspy import scrape_jobs
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.db import SessionLocal, ensure_schema, schema_drift
from backend.app.models import (
    Company,
    Job,
    JobStatus,
    ScrapeRun,
    ScrapeSource,
    ScrapeSourceStatus,
)
from backend.app.services import ats_backends, job_sources
from backend.app.services.http_client import get_client
from backend.app.services.career_pages import extract_emails

logger = logging.getLogger(__name__)

_RUN_LOCK = threading.Lock()

# JobSpy reports amounts in the posting's own currency. Only INR amounts can
# be compared against the CTC band, which is expressed in lakhs per annum.
SALARY_CURRENCY = "INR"

# Amounts are published per period; the band is per annum.
SALARY_ANNUAL_FACTORS = {
    "yearly": 1,
    "annual": 1,
    "monthly": 12,
    "weekly": 52,
    "daily": 260,
    "hourly": 2080,
}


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


def _salary(row) -> tuple[float | None, float | None]:
    """Extract INR salary bounds from a row, ignoring foreign currencies."""
    currency = str(_get(row, "currency", "") or _get(row, "salary_currency", "") or "").upper()
    if currency and currency != SALARY_CURRENCY:
        return None, None
    minimum = _get(row, "salary_min")
    if minimum is None:
        minimum = _get(row, "min_amount")
    maximum = _get(row, "salary_max")
    if maximum is None:
        maximum = _get(row, "max_amount")
    factor = SALARY_ANNUAL_FACTORS.get(str(_get(row, "interval", "") or "").lower())
    if factor is None:
        factor = SALARY_ANNUAL_FACTORS.get(
            str(_get(row, "salary_period", "") or "").lower(), 1
        )
    return _as_float(minimum, factor), _as_float(maximum, factor)


def _as_float(value, factor: float = 1.0) -> float | None:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
        return float(value) * factor
    except (TypeError, ValueError):
        return None


def _job_from_row(
    row,
    source_id: int | None = None,
    company_id: int | None = None,
) -> Job | None:
    """Build an unsaved Job row from a scraped record."""
    job_url = _get(row, "job_url")
    if not job_url:
        return None
    title = _get(row, "title")
    company = _get(row, "company")
    location = _get(row, "location")
    description = _get(row, "description")
    salary_min, salary_max = _salary(row)
    emails_found = extract_emails(description or "")
    return Job(
        source=str(_get(row, "site", "unknown")),
        job_url=str(job_url),
        dedupe_hash=compute_dedupe_hash(title, company, location),
        title=title,
        company_name=company,
        company_id=company_id,
        location=location,
        is_remote=bool(_get(row, "is_remote", False)),
        description=description,
        date_posted=_get(row, "date_posted"),
        salary_min=salary_min,
        salary_max=salary_max,
        emails_found=emails_found,
        scrape_source_id=source_id,
        status=JobStatus.NEW,
    )


def _existing_keys(db: Session, jobs: list[Job]) -> set[str]:
    """One query for every job_url / dedupe_hash already stored."""
    urls = [job.job_url for job in jobs if job.job_url]
    hashes = [job.dedupe_hash for job in jobs if job.dedupe_hash]
    found: set[str] = set()
    for values, column in ((urls, Job.job_url), (hashes, Job.dedupe_hash)):
        for chunk in _chunks(values, 400):
            rows = db.query(column).filter(column.in_(chunk)).all()
            found.update(value for (value,) in rows)
    return found


def _chunks(values: list[str], size: int) -> list[list[str]]:
    return [values[i : i + size] for i in range(0, len(values), size)]


def _store_rows(
    db: Session,
    rows: list,
    source_id: int | None = None,
    company_ids: dict[str, int] | None = None,
) -> int:
    """
    Insert many rows with two queries instead of one per row.

    Existing URLs and dedupe hashes are filtered in a single pass, and a
    duplicate that slips through is caught by the unique constraints.
    """
    jobs: list[Job] = []
    for row in rows:
        company_id = _get(row, "company_id")
        if company_id is None and company_ids:
            company_name = str(_get(row, "company", "") or "").strip().lower()
            company_id = company_ids.get(company_name)
        job = _job_from_row(row, source_id=source_id, company_id=company_id)
        if job is not None:
            jobs.append(job)
    if not jobs:
        return 0

    existing = _existing_keys(db, jobs)
    fresh = [job for job in jobs if job.job_url not in existing and job.dedupe_hash not in existing]
    if not fresh:
        return 0

    db.add_all(fresh)
    try:
        db.flush()
    except Exception:  # noqa: BLE001  (concurrent insert / unique clash)
        db.rollback()
        return _store_rows_slow(db, rows, source_id=source_id, company_ids=company_ids)
    return len(fresh)


def _store_rows_slow(
    db: Session,
    rows: list,
    source_id: int | None = None,
    company_ids: dict[str, int] | None = None,
) -> int:
    """Insert rows one by one, skipping the ones that clash."""
    inserted = 0
    for row in rows:
        company_id = _get(row, "company_id")
        if company_id is None and company_ids:
            company_name = str(_get(row, "company", "") or "").strip().lower()
            company_id = company_ids.get(company_name)
        job = _job_from_row(row, source_id=source_id, company_id=company_id)
        if job is None:
            continue
        exists = (
            db.query(Job.id)
            .filter((Job.job_url == job.job_url) | (Job.dedupe_hash == job.dedupe_hash))
            .first()
        )
        if exists:
            continue
        db.add(job)
        try:
            db.flush()
        except Exception:  # noqa: BLE001  (concurrent insert / unique clash)
            db.rollback()
            continue
        inserted += 1
    return inserted


def _store_row(
    db: Session,
    row,
    source_id: int | None = None,
    company_id: int | None = None,
) -> bool:
    row_company_id = _get(row, "company_id")
    if row_company_id is not None:
        company_id = row_company_id
    job = _job_from_row(row, source_id=source_id, company_id=company_id)
    if job is None:
        return False
    exists = (
        db.query(Job.id)
        .filter((Job.job_url == job.job_url) | (Job.dedupe_hash == job.dedupe_hash))
        .first()
    )
    if exists:
        return False
    db.add(job)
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
    Scrape every configured site in one JobSpy call.

    JobSpy scrapes the sites concurrently by itself, so one call per profile
    replaces the old serial loop with its sleeps between sites. A site that
    fails never aborts the run: JobSpy records the failure and the remaining
    sites still return rows. When the combined call itself raises, each site
    is retried on its own so one blocked site cannot lose the others.
    """
    db: Session = SessionLocal()
    stats = {"inserted": 0, "found": 0, "sites": {}, "errors": {}}
    try:
        search_term = " OR ".join(terms)
        location = locations[0] if locations else None

        df = None
        try:
            df = scrape_jobs(
                site_name=list(sites),
                search_term=search_term,
                location=location,
                results_wanted=results_wanted,
                hours_old=hours_old,
                country_indeed=country_indeed,
            )
        except Exception as e:  # noqa: BLE001
            logger.warning("Combined scrape failed for %s: %s", name, e)
            df = None

        rows_by_site: dict[str, list] = {}
        if df is not None and len(df) > 0:
            for _, row in df.iterrows():
                site = str(_get(row, "site", "unknown"))
                rows_by_site.setdefault(site, []).append(row)

        # JobSpy records a site's failure without raising, so a site that came
        # back empty is retried on its own: the error is then recorded instead
        # of being reported as "no results".
        for site in sites:
            if site in rows_by_site:
                continue
            site_rows, error = _scrape_single_site(
                site,
                search_term=search_term,
                location=location,
                results_wanted=results_wanted,
                hours_old=hours_old,
                country_indeed=country_indeed,
            )
            if error:
                stats["errors"][site] = error
                continue
            rows_by_site.setdefault(site, []).extend(site_rows)

        for site in sites:
            site_rows = rows_by_site.get(site, [])
            inserted = _store_rows(db, site_rows)
            db.commit()
            stats["sites"][site] = inserted
            stats["found"] += len(site_rows)
            stats["inserted"] += inserted
            logger.info("Site %s: inserted %d new jobs", site, inserted)

        for site, site_rows in rows_by_site.items():
            if site not in stats["sites"]:
                inserted = _store_rows(db, site_rows)
                db.commit()
                stats["sites"][site] = inserted
                stats["found"] += len(site_rows)
                stats["inserted"] += inserted

        return stats
    finally:
        db.close()


def _scrape_single_site(
    site: str,
    search_term: str,
    location: str | None,
    results_wanted: int,
    hours_old: int,
    country_indeed: str,
) -> tuple[list, str | None]:
    """Scrape one site on its own; used when the combined call fails."""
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
        return [], str(e)

    if df is None or len(df) == 0:
        return [], None
    rows = []
    for _, row in df.iterrows():
        row_data = row.to_dict() if hasattr(row, "to_dict") else dict(row)
        row_data.setdefault("site", site)
        rows.append(row_data)
    return rows, None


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


def _company_ids(db: Session, names: list[str]) -> dict[str, int]:
    """Map lower-cased company names to their ids in one query."""
    cleaned = [str(name or "").strip().lower() for name in names if name]
    unique = list(dict.fromkeys(cleaned))
    if not unique:
        return {}
    mapping: dict[str, int] = {}
    for chunk in _chunks(unique, 400):
        rows = (
            db.query(Company.name, Company.id)
            .filter(func.lower(Company.name).in_(chunk))
            .all()
        )
        for name, company_id in rows:
            mapping[str(name).strip().lower()] = company_id
    return mapping


def scrape_source(
    db: Session,
    source: ScrapeSource,
    timeout: float = 12.0,
) -> dict:
    """Fetch one configured source and store its jobs. Never raises."""
    started = time.monotonic()
    found = 0
    inserted = 0
    error: str | None = None

    try:
        jobs, validators = _fetch_source_with_validators(source, timeout=timeout)
        found = len(jobs)
        rows = [job.as_row() for job in jobs]
        company_ids = _company_ids(db, [job.company for job in jobs])
        if source.company_id:
            for row in rows:
                row["company_id"] = source.company_id
        inserted = _store_rows(db, rows, source_id=source.id, company_ids=company_ids)
        db.commit()
        status = ScrapeSourceStatus.OK.value
    except Exception as e:  # noqa: BLE001
        logger.warning("Source %s failed: %s", source.name, e)
        error = str(e)[:500]
        status = ScrapeSourceStatus.ERROR.value
        validators = ""
        db.rollback()

    source.last_run_at = datetime.now(timezone.utc)
    source.last_status = status
    source.last_error = error
    source.last_inserted = inserted
    source.jobs_found = found
    source.jobs_inserted = inserted
    source.total_inserted = (source.total_inserted or 0) + inserted
    source.status = status
    if validators:
        source.etag = validators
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


def fetch_source_jobs(source: ScrapeSource, timeout: float = 12.0) -> list[job_sources.ScrapedJob]:
    """Fetch a source's postings without touching the database."""
    return job_sources.fetch_jobs(
        source.url,
        source.provider or None,
        timeout=timeout,
        ats_type=source.ats_type or None,
        ats_slug=source.ats_slug or None,
    )


def _fetch_source_with_validators(
    source: ScrapeSource,
    timeout: float = 12.0,
) -> tuple[list[job_sources.ScrapedJob], str]:
    """Fetch one source and collect the HTTP validators it handed us."""
    client = get_client()
    client.seed_validators(source.etag)
    with client.capture() as capture:
        jobs = fetch_source_jobs(source, timeout=timeout)
    return jobs, capture.to_json()


def _scrape_sources_parallel(
    db: Session,
    sources: list[ScrapeSource],
    timeout: float = 12.0,
    concurrency: int = 8,
) -> list[dict]:
    """
    Fetch every source over the network at once, then store the results.

    The network phase is the slow part and touches no shared state, so it runs
    in a thread pool. The database phase stays serial: SQLite writes are the
    bottleneck and parallel writers only cause lock contention.
    """
    if not sources:
        return []

    results: list[dict] = []
    workers = max(1, min(concurrency, len(sources)))

    def fetch(source: ScrapeSource):
        try:
            jobs, validators = _fetch_source_with_validators(source, timeout=timeout)
            return source, jobs, validators, None
        except Exception as e:  # noqa: BLE001
            return source, [], "", str(e)[:500]

    with ThreadPoolExecutor(max_workers=workers) as pool:
        fetched = list(pool.map(fetch, sources))

    for source, jobs, validators, error in fetched:
        started = time.monotonic()
        inserted = 0
        if error is None:
            try:
                rows = [job.as_row() for job in jobs]
                company_ids = _company_ids(db, [job.company for job in jobs])
                if source.company_id:
                    for row in rows:
                        row["company_id"] = source.company_id
                inserted = _store_rows(db, rows, source_id=source.id, company_ids=company_ids)
                db.commit()
                status = ScrapeSourceStatus.OK.value
            except Exception as e:  # noqa: BLE001
                logger.warning("Source %s failed to store: %s", source.name, e)
                error = str(e)[:500]
                status = ScrapeSourceStatus.ERROR.value
                db.rollback()
        else:
            status = ScrapeSourceStatus.ERROR.value

        source.last_run_at = datetime.now(timezone.utc)
        source.last_status = status
        source.last_error = error
        source.last_inserted = inserted
        source.jobs_found = len(jobs)
        source.jobs_inserted = inserted
        source.total_inserted = (source.total_inserted or 0) + inserted
        source.status = status
        if validators:
            source.etag = validators
        db.commit()

        results.append(
            {
                "source_id": source.id,
                "name": source.name,
                "kind": source.kind,
                "provider": source.provider,
                "found": len(jobs),
                "inserted": inserted,
                "status": status,
                "error": error,
                "duration_seconds": round(time.monotonic() - started, 2),
            }
        )
    return results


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
            ats_type, ats_slug = _resolve_ats(spec)
            existing = db.query(ScrapeSource).filter(ScrapeSource.name == spec["name"]).first()
            if existing:
                existing.url = spec["url"]
                existing.kind = spec["kind"]
                existing.provider = spec["provider"]
                existing.company_id = company.id
                if ats_type:
                    existing.ats_type = ats_type
                    existing.ats_slug = ats_slug
                refreshed += 1
                continue
            db.add(
                ScrapeSource(
                    kind=spec["kind"],
                    provider=spec["provider"],
                    name=spec["name"],
                    url=spec["url"],
                    company_id=company.id,
                    ats_type=ats_type,
                    ats_slug=ats_slug,
                    enabled=True,
                    status=ScrapeSourceStatus.PENDING.value,
                )
            )
            added += 1
    db.commit()
    return {"added": added, "refreshed": refreshed, "scanned": len(companies), "errors": errors}


def _resolve_ats(spec: dict) -> tuple[str | None, str | None]:
    """Resolve the (ats_type, ats_slug) pair for a discovered source."""
    url = spec.get("url") or ""
    resolved = ats_backends.resolve(url)
    if resolved:
        return resolved
    provider = spec.get("provider") or ""
    if provider and provider != "generic":
        return provider, None
    return None, None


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
        ats_type, ats_slug = _resolve_ats(spec)
        db.add(
            ScrapeSource(
                kind=kind,
                provider=spec.get("provider") or detected or "generic",
                name=name,
                url=url,
                company_id=spec.get("company_id") or company_id,
                ats_type=ats_type,
                ats_slug=ats_slug,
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

        if not ensure_schema():
            logger.warning("Database schema could not be verified; the run may fail")
        else:
            drift = schema_drift()
            if drift:
                message = (
                    "database schema is out of date ("
                    + ", ".join(drift)
                    + ") - run `make migrate`"
                )
                logger.error(message)
                detail["errors"]["schema"] = message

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
                found += stats.get("found", sum(stats["sites"].values()))
                for site, message in stats["errors"].items():
                    detail["errors"][site] = message

        if include_sources:
            try:
                query = db.query(ScrapeSource).filter(ScrapeSource.enabled.is_(True))
                if max_sources:
                    query = query.order_by(
                        ScrapeSource.last_run_at.is_(None).desc(), ScrapeSource.id
                    ).limit(max_sources)
                else:
                    query = query.order_by(
                        ScrapeSource.last_run_at.is_(None).desc(), ScrapeSource.id
                    )
                sources = query.all()
            except Exception as e:  # noqa: BLE001
                logger.error("Could not read the scrape sources: %s", e)
                detail["errors"]["sources"] = str(e)
                sources = []
            timeout = float(scraping.get("timeout_seconds", 12) or 12)
            concurrency = int(scraping.get("source_concurrency", 8) or 8)
            try:
                results = _scrape_sources_parallel(
                    db, sources, timeout=timeout, concurrency=concurrency
                )
            except Exception as e:  # noqa: BLE001
                logger.error("The company sources phase failed: %s", e)
                detail["errors"]["sources"] = str(e)
                results = []
            for result in results:
                detail["sources"].append(result)
                found += result["found"]
                inserted += result["inserted"]
                if result["status"] == "ok":
                    sources_ok += 1
                else:
                    sources_failed += 1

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

"""Link scraped jobs to the imported sheet companies."""

from __future__ import annotations

import logging
from urllib.parse import urlparse

from rapidfuzz import fuzz, process
from sqlalchemy.orm import Session

from backend.app.models import Company, Job, ScrapeSource
from backend.app.services.importer import normalize_company_name

logger = logging.getLogger(__name__)

FUZZY_THRESHOLD = 90


def _host(value: str | None) -> str | None:
    if not value:
        return None
    text = str(value).strip().lower()
    if "://" not in text:
        text = f"http://{text}"
    host = urlparse(text).hostname or ""
    host = host.lower().removeprefix("www.")
    return host or None


def _registrable(host: str | None) -> str | None:
    if not host:
        return None
    parts = [p for p in host.split(".") if p]
    if len(parts) >= 2:
        return ".".join(parts[-2:])
    return parts[0] if parts else None


def _domain_index(db: Session) -> dict[str, list[int]]:
    index: dict[str, list[int]] = {}
    for company_id, domain in db.query(Company.id, Company.domain).all():
        if not domain:
            continue
        host = _host(domain)
        if not host:
            continue
        for key in (host, _registrable(host)):
            if not key:
                continue
            bucket = index.setdefault(key, [])
            if company_id not in bucket:
                bucket.append(company_id)
    return index


def _normalized_index(db: Session) -> dict[str, int]:
    index: dict[str, int] = {}
    for company_id, name, normalized in db.query(Company.id, Company.name, Company.normalized_name).all():
        for key in (normalized, normalize_company_name(name or "")):
            if key and key not in index:
                index[key] = company_id
    return index


def match_job_company(
    db: Session,
    job: Job,
    *,
    normalized: dict[str, int] | None = None,
    domains: dict[str, list[int]] | None = None,
    fuzzy_names: list[str] | None = None,
) -> tuple[int | None, str]:
    """
    Find the sheet company a job belongs to.

    Priority: scrape source link, exact normalized name, job URL domain, then a
    fuzzy name match above the threshold.
    """
    if job.scrape_source_id:
        source = db.get(ScrapeSource, job.scrape_source_id)
        if source and source.company_id:
            return source.company_id, "source"

    normalized = normalized if normalized is not None else _normalized_index(db)
    domains = domains if domains is not None else _domain_index(db)

    name = normalize_company_name(job.company_name or "")
    if name and name in normalized:
        return normalized[name], "name"

    host = _host(job.job_url)
    for key in (host, _registrable(host)):
        if key and key in domains:
            bucket = domains[key]
            if len(bucket) == 1:
                return bucket[0], "domain"
            if bucket:
                return None, "domain_ambiguous"

    if fuzzy_names is None:
        fuzzy_names = [name] if name else []
    if fuzzy_names:
        match = process.extractOne(
            job.company_name or "",
            fuzzy_names,
            scorer=fuzz.token_sort_ratio,
        )
        if match and match[1] >= FUZZY_THRESHOLD:
            return normalized.get(match[0]), "fuzzy"

    return None, "none"


def link_jobs_to_companies(db: Session) -> dict:
    """Backfill `Job.company_id` for jobs that are not linked to a sheet company."""
    jobs = (
        db.query(Job)
        .filter(Job.company_id.is_(None))
        .order_by(Job.id)
        .all()
    )
    if not jobs:
        return {"linked": 0, "considered": 0, "reasons": {}}

    normalized = _normalized_index(db)
    domains = _domain_index(db)
    fuzzy_names = list(normalized.keys())

    linked = 0
    reasons: dict[str, int] = {}
    created_companies = 0
    for job in jobs:
        company_id, reason = match_job_company(
            db,
            job,
            normalized=normalized,
            domains=domains,
            fuzzy_names=fuzzy_names,
        )
        reasons[reason] = reasons.get(reason, 0) + 1
        if company_id:
            job.company_id = company_id
            linked += 1
        elif job.company_name:
            normalized_name = normalize_company_name(job.company_name)
            if normalized_name:
                company = (
                    db.query(Company)
                    .filter(Company.normalized_name == normalized_name)
                    .first()
                )
                if not company:
                    company = Company(
                        name=job.company_name,
                        normalized_name=normalized_name,
                    )
                    db.add(company)
                    db.flush()
                    created_companies += 1
                job.company_id = company.id
                linked += 1
                reasons["created_company"] = reasons.get("created_company", 0) + 1

    db.commit()
    logger.info(
        "Linked %d/%d jobs to sheet companies (%d companies created)",
        linked,
        len(jobs),
        created_companies,
    )
    return {"linked": linked, "considered": len(jobs), "reasons": reasons, "companies_created": created_companies}

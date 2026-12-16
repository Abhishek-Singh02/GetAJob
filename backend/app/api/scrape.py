import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.app.api.deps import get_db
from backend.app.config import config_yaml
from backend.app.models import ScrapeSource
from backend.app.schemas import ScrapeResult
from backend.app.services import scraper

router = APIRouter(prefix="/scrape", tags=["scrape"])


class SourceImportRequest(BaseModel):
    sources: list[dict]


class SourceUpdate(BaseModel):
    enabled: bool | None = None
    url: str | None = None
    name: str | None = None
    notes: str | None = None


@router.get("/status")
def scrape_status(db: Session = Depends(get_db)):
    """Current scraper state: active run, last run, sources and job counters."""
    return scraper.scrape_status(db)


@router.get("/runs")
def scrape_runs(limit: int = Query(20, le=100), db: Session = Depends(get_db)):
    return scraper.list_runs(db, limit=limit)


@router.get("/sources")
def scrape_sources(db: Session = Depends(get_db)):
    sources = db.query(ScrapeSource).order_by(ScrapeSource.id).all()
    return [
        {
            "id": source.id,
            "kind": source.kind,
            "provider": source.provider,
            "name": source.name,
            "url": source.url,
            "company_id": source.company_id,
            "enabled": bool(source.enabled),
            "status": source.status,
            "last_run_at": source.last_run_at.isoformat() if source.last_run_at else None,
            "last_status": source.last_status,
            "last_error": source.last_error,
            "last_inserted": source.last_inserted or 0,
            "total_inserted": source.total_inserted or 0,
            "jobs_found": source.jobs_found or 0,
            "notes": source.notes,
        }
        for source in sources
    ]


@router.patch("/sources/{source_id}")
def update_source(source_id: int, payload: SourceUpdate, db: Session = Depends(get_db)):
    source = db.get(ScrapeSource, source_id)
    if not source:
        raise HTTPException(status_code=404, detail="Source not found")
    if payload.enabled is not None:
        source.enabled = payload.enabled
    if payload.url is not None:
        source.url = payload.url
    if payload.name is not None:
        source.name = payload.name
    if payload.notes is not None:
        source.notes = payload.notes
    db.commit()
    db.refresh(source)
    return {"id": source.id, "enabled": bool(source.enabled), "name": source.name, "url": source.url}


@router.delete("/sources/{source_id}")
def delete_source(source_id: int, db: Session = Depends(get_db)):
    """Remove a source. Jobs already scraped from it are kept."""
    source = db.get(ScrapeSource, source_id)
    if not source:
        raise HTTPException(status_code=404, detail="Source not found")
    db.delete(source)
    db.commit()
    return {"deleted": source_id}


@router.post("/sources/refresh")
def refresh_sources(limit: int = Query(25, le=200), db: Session = Depends(get_db)):
    """Probe company domains for ATS boards and career pages, then register them."""
    timeout = float((config_yaml.get("scraping") or {}).get("timeout_seconds", 10) or 10)
    return scraper.refresh_sources(db, limit=limit, timeout=timeout)


@router.post("/sources/import")
def import_sources(payload: SourceImportRequest, db: Session = Depends(get_db)):
    return scraper.import_sources(db, payload.sources)


@router.post("/run")
async def trigger_scrape(
    portals: bool = Query(True),
    sources: bool = Query(True),
    max_sources: int | None = Query(None, ge=1, le=500),
):
    """Start a scrape in the background and return the run record immediately."""
    if scraper.scrape_in_progress():
        raise HTTPException(status_code=409, detail="A scrape is already running")

    run = scraper.create_run(trigger="manual")
    asyncio.create_task(
        _run_in_background(
            run.id,
            include_portals=portals,
            include_sources=sources,
            max_sources=max_sources,
        )
    )
    return {
        "id": run.id,
        "status": run.status,
        "trigger": run.trigger,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "inserted": 0,
        "found": 0,
        "sources_ok": 0,
        "sources_failed": 0,
        "duration_seconds": None,
        "detail": None,
        "error": None,
    }


async def _run_in_background(run_id: int, **kwargs) -> None:
    try:
        await asyncio.to_thread(scraper.execute_run, run_id, **kwargs)
    except Exception:  # noqa: BLE001
        import logging

        logging.getLogger(__name__).exception("Background scrape run %s failed", run_id)


@router.post("/run/sync", response_model=ScrapeResult)
def trigger_scrape_sync():
    """Legacy synchronous portal-only scrape (kept for CLI compatibility)."""
    profiles = config_yaml.get("search_profiles", [])
    if not profiles:
        raise HTTPException(status_code=400, detail="No search_profiles configured in config.yaml")

    total = 0
    sites: dict[str, int] = {}
    errors: dict[str, str] = {}
    for profile in profiles:
        stats = scraper.scrape_and_store(
            name=profile["name"],
            terms=profile["terms"],
            locations=profile.get("locations", []),
            sites=profile.get("sites", []),
            hours_old=profile.get("hours_old", 72),
            results_wanted=profile.get("results_wanted", 50),
            country_indeed=profile.get("country_indeed", "India"),
        )
        total += stats["inserted"]
        for site, count in stats["sites"].items():
            sites[site] = sites.get(site, 0) + count
        errors.update(stats["errors"])

    return ScrapeResult(inserted=total, sites=sites, errors=errors)

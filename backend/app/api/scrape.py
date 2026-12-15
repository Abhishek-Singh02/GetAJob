from fastapi import APIRouter, HTTPException

from backend.app.config import config_yaml
from backend.app.schemas import ScrapeResult
from backend.app.services.scraper import scrape_and_store

router = APIRouter(prefix="/scrape", tags=["scrape"])


@router.post("/run", response_model=ScrapeResult)
def trigger_scrape():
    profiles = config_yaml.get("search_profiles", [])
    if not profiles:
        raise HTTPException(status_code=400, detail="No search_profiles configured in config.yaml")

    total = 0
    sites: dict[str, int] = {}
    errors: dict[str, str] = {}
    for profile in profiles:
        stats = scrape_and_store(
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

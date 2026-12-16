"""Adapter around the ``ats-scrapers`` package plus its company directory.

``ats-scrapers`` knows 95+ ATS shapes (Workday, SmartRecruiters, Jobvite,
Recruitee, Personio, …) and ships a free daily dataset of the companies that
use them. We use it as the long-tail backend: the native readers in
:mod:`backend.app.services.job_sources` stay first for the providers they
cover well, and this module handles everything else.

The company directory is downloaded once and cached on disk so discovery does
not re-download ~20 MB on every run.
"""

from __future__ import annotations

import csv
import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_MANIFEST_URL = "https://storage.stapply.ai/jobs/v1/manifest.json"
DEFAULT_COMPANIES_URL = "https://storage.stapply.ai/jobs/v1/companies.csv"

CACHE_DIR = Path(__file__).resolve().parents[3] / "data" / "cache"
COMPANIES_CACHE = CACHE_DIR / "companies.csv"
COMPANIES_CACHE_META = CACHE_DIR / "companies.meta.json"


class AtsBackendError(RuntimeError):
    """Raised when the ats-scrapers backend cannot serve a request."""


@dataclass(frozen=True)
class DirectoryEntry:
    """One company in the ats-scrapers directory."""

    ats: str
    name: str
    slug: str
    url: str


def _backend_config() -> dict[str, Any]:
    try:
        from backend.app.config import config_yaml

        scraping = config_yaml.get("scraping") or {}
    except Exception:  # noqa: BLE001
        scraping = {}
    return scraping.get("ats_backend") or {}


def available() -> bool:
    """True when the optional ``ats-scrapers`` dependency is importable."""
    if not _backend_config().get("enabled", True):
        return False
    try:
        import ats_scrapers  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


def directory_enabled() -> bool:
    """True when the company directory may be downloaded and queried."""
    return bool(_backend_config().get("directory_enabled", True))


def directory_ttl_seconds() -> float:
    hours = float(_backend_config().get("directory_ttl_hours", 24) or 24)
    return hours * 3600.0


def supported_ats() -> list[str]:
    """ATS types this backend can scrape."""
    try:
        from ats_scrapers import list_ats
    except Exception:  # noqa: BLE001
        return []
    return sorted({str(getattr(ats, "value", ats)) for ats in list_ats()})


def resolve(url: str) -> tuple[str, str] | None:
    """Map a careers URL to ``(ats_type, slug)`` or None when unknown."""
    if not url:
        return None
    try:
        from ats_scrapers import resolve_careers_url
    except Exception:  # noqa: BLE001
        return None
    try:
        resolved = resolve_careers_url(url)
    except Exception as e:  # noqa: BLE001
        logger.debug("ats-scrapers could not resolve %s: %s", url, e)
        return None
    if not resolved:
        return None
    return str(getattr(resolved.ats, "value", resolved.ats)), str(resolved.slug)


def fetch(ats_type: str, slug: str, timeout: float = 30.0) -> list[dict[str, Any]]:
    """
    Fetch every active posting for one company board.

    Returns plain dicts shaped like :class:`job_sources.ScrapedJob` fields so
    this module stays independent of the source module.
    """
    try:
        from ats_scrapers.scrapers.base import get_scraper
    except Exception as e:  # noqa: BLE001
        raise AtsBackendError(f"ats-scrapers is not installed: {e}") from e

    try:
        scraper = get_scraper(ats_type, slug, timeout=timeout)
        jobs = scraper.fetch()
    except Exception as e:  # noqa: BLE001
        raise AtsBackendError(f"ats-scrapers failed for {ats_type}:{slug}: {e}") from e

    rows: list[dict[str, Any]] = []
    for job in jobs:
        rows.append(
            {
                "title": str(getattr(job, "title", "") or ""),
                "company": str(getattr(job, "company", "") or slug),
                "url": str(getattr(job, "url", "") or ""),
                "location": str(getattr(job, "location", "") or ""),
                "description": str(getattr(job, "description", "") or ""),
                "date_posted": getattr(job, "posted_at", None),
                "is_remote": bool(getattr(job, "is_remote", False)),
                "provider": str(getattr(job, "ats_type", ats_type) or ats_type),
                "ats_type": str(getattr(job, "ats_type", ats_type) or ats_type),
                "salary_min": getattr(job, "salary_min", None),
                "salary_max": getattr(job, "salary_max", None),
                "salary_currency": getattr(job, "salary_currency", None),
                "salary_period": getattr(job, "salary_period", None),
            }
        )
    return rows


def find_company(name: str, limit: int = 5) -> list[DirectoryEntry]:
    """Look a company up in the cached directory by name or slug."""
    if not directory_enabled():
        return []
    index = _load_index(allow_download=False)
    if not index:
        return []
    needle = _normalise(name)
    if not needle:
        return []

    exact: list[DirectoryEntry] = []
    prefix: list[DirectoryEntry] = []
    partial: list[DirectoryEntry] = []
    for key, entries in index.items():
        if key == needle:
            exact.extend(entries)
        elif key.startswith(needle):
            prefix.extend(entries)
        elif needle in key:
            partial.extend(entries)
    matches = exact + prefix + partial
    return matches[:limit]


def _normalise(name: str) -> str:
    return "".join(ch for ch in str(name or "").lower() if ch.isalnum())


def _cache_is_fresh(ttl_seconds: float) -> bool:
    if not COMPANIES_CACHE.exists() or not COMPANIES_CACHE_META.exists():
        return False
    try:
        meta = json.loads(COMPANIES_CACHE_META.read_text())
    except (OSError, json.JSONDecodeError):
        return False
    fetched_at = float(meta.get("fetched_at") or 0)
    return (time.time() - fetched_at) < ttl_seconds


def _write_meta(ttl_seconds: float) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    COMPANIES_CACHE_META.write_text(
        json.dumps({"fetched_at": time.time(), "ttl_seconds": ttl_seconds})
    )


def _read_cache() -> list[DirectoryEntry]:
    if not COMPANIES_CACHE.exists():
        return []
    rows: list[DirectoryEntry] = []
    with COMPANIES_CACHE.open("r", newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            rows.append(
                DirectoryEntry(
                    ats=row.get("ats", ""),
                    name=row.get("name", ""),
                    slug=row.get("slug", ""),
                    url=row.get("url", ""),
                )
            )
    return rows


def _download_directory(url: str, timeout: float) -> list[DirectoryEntry]:
    """Download the directory to disk and parse it from there."""
    from backend.app.services.http_client import get_client

    get_client().download_to_file(url, COMPANIES_CACHE, timeout=timeout)
    return _read_cache()


_index: dict[str, list[DirectoryEntry]] | None = None


def _load_index(
    ttl_seconds: float | None = None,
    timeout: float = 300.0,
    allow_download: bool = True,
) -> dict[str, list[DirectoryEntry]]:
    """Return the normalised-name index, downloading the directory if stale."""
    global _index
    if _index is not None:
        return _index

    if ttl_seconds is None:
        ttl_seconds = directory_ttl_seconds()

    rows: list[DirectoryEntry] | None = None
    if _cache_is_fresh(ttl_seconds):
        rows = _read_cache()
    elif allow_download:
        try:
            rows = _download_directory(DEFAULT_COMPANIES_URL, timeout)
            _write_meta(ttl_seconds)
        except Exception as e:  # noqa: BLE001
            logger.warning("Company directory download failed: %s", e)
            if COMPANIES_CACHE.exists():
                rows = _read_cache()
            else:
                rows = []
    else:
        rows = _read_cache() if COMPANIES_CACHE.exists() else []

    index: dict[str, list[DirectoryEntry]] = {}
    for row in rows:
        key = _normalise(row.name) or _normalise(row.slug)
        if not key:
            continue
        index.setdefault(key, []).append(row)
    _index = index
    return _index


def sync_directory(timeout: float = 300.0) -> dict[str, Any]:
    """Download the company directory and refresh the in-memory index."""
    ttl_seconds = directory_ttl_seconds()
    try:
        rows = _download_directory(DEFAULT_COMPANIES_URL, timeout)
    except Exception as e:  # noqa: BLE001
        raise AtsBackendError(f"Company directory download failed: {e}") from e
    _write_meta(ttl_seconds)
    reset_directory_cache()
    index = _load_index(ttl_seconds, allow_download=False)
    return {"companies": len(index), "fetched_at": time.time()}


def reset_directory_cache() -> None:
    """Forget the in-memory index (used by tests)."""
    global _index
    _index = None

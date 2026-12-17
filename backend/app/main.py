from contextlib import asynccontextmanager
import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api import (
    accounts,
    companies,
    contacts,
    emails,
    imports,
    jobs,
    overview,
    queue,
    runs,
    scrape,
    settings as settings_api,
    stats,
    templates,
    tracker as tracker_api,
)
from backend.app.config import config_yaml
from backend.app.db import SessionLocal
from backend.app.models import Account, Document, Template

logger = logging.getLogger(__name__)


def _seed_accounts() -> None:
    from backend.app.config import settings

    configured = config_yaml.get("accounts", {})
    addresses = {"A": settings.GMAIL_A_ADDRESS, "B": settings.GMAIL_B_ADDRESS}
    db = SessionLocal()
    try:
        for label in ("A", "B"):
            if db.query(Account).filter(Account.label == label).first():
                continue
            cfg = configured.get(label, {})
            db.add(Account(label=label, address=addresses.get(label, ""), role=cfg.get("role", "")))
        db.commit()
    finally:
        db.close()


_DOC_FILES = {
    "resume_a": "documents/cvs/Abhishek_Singh_Senior_Frontend_Engineer.pdf",
    "resume_b": "documents/cvs/Abhishek_Singh_Fullstack_Engineer.pdf",
    "cover_a": "documents/cover-letters/Cover_Abhishek_Singh_Senior_Frontend_Engineer.pdf",
    "cover_b": "documents/cover-letters/Cover_Abhishek_Singh_Fullstack_Engineer.pdf",
}


def _seed_documents() -> None:
    root = Path(__file__).resolve().parents[2] / "data"
    db = SessionLocal()
    try:
        for label, rel in _DOC_FILES.items():
            if db.query(Document).filter(Document.label == label).first():
                continue
            path = root / rel
            if path.exists():
                db.add(Document(label=label, path=str(path)))
        db.commit()
    finally:
        db.close()


def _seed_templates() -> None:
    from backend.app.services.default_templates import DEFAULT_TEMPLATES

    db = SessionLocal()
    try:
        for spec in DEFAULT_TEMPLATES:
            existing = (
                db.query(Template)
                .filter(
                    Template.name == spec["name"],
                    Template.kind == spec["kind"],
                    Template.role_family == spec["role_family"],
                )
                .first()
            )
            if existing:
                continue
            db.add(Template(active=True, **spec))
        db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    import os

    _seed_accounts()
    _seed_documents()
    _seed_templates()
    _warm_scraper()
    _link_jobs_to_companies()
    if os.getenv("DISABLE_SCHEDULER", "").lower() not in ("1", "true", "yes"):
        from backend.app.workers.scheduler import shutdown_scheduler, start_scheduler

        start_scheduler()
        try:
            yield
        finally:
            shutdown_scheduler()
    else:
        yield


def _warm_scraper() -> None:
    """Make sure the database matches the models before a scrape reads it."""
    from backend.app.db import ensure_schema, schema_drift

    ensure_schema()
    drift = schema_drift()
    if drift:
        logger.error(
            "Database schema is out of date (%s) - run `make migrate`",
            ", ".join(drift),
        )


def _link_jobs_to_companies() -> None:
    """Link scraped jobs to the imported sheet companies so they can be used."""
    from backend.app.services.company_match import link_jobs_to_companies

    db = SessionLocal()
    try:
        result = link_jobs_to_companies(db)
    except Exception as e:  # noqa: BLE001
        logger.warning("Could not link jobs to companies: %s", e)
        return
    finally:
        db.close()
    if result.get("linked"):
        logger.info("Linked %s job(s) to imported companies", result["linked"])


app = FastAPI(title="GetAJob API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for module in (
    jobs,
    contacts,
    companies,
    templates,
    accounts,
    emails,
    runs,
    queue,
    imports,
    scrape,
    settings_api,
    stats,
    tracker_api,
    overview,
):
    app.include_router(module.router)


@app.get("/")
def root():
    return {"message": "GetAJob API", "docs": "/docs", "dry_run": __import__("backend.app.config", fromlist=["settings"]).settings.DRY_RUN}

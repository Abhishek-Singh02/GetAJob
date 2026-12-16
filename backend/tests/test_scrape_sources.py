"""Tests for the ATS / career-page source discovery and the scraper API."""

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.api.deps import get_db
from backend.app.main import app
from backend.app.models import Company, Job, ScrapeRun, ScrapeSource
from backend.app.services import job_sources, scraper

GH_BOARD = {
    "jobs": [
        {
            "title": "Senior Frontend Engineer",
            "company_name": "Acme",
            "location": {"name": "Pune, India"},
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/1",
            "content": "<p>Build great products with React.</p>",
        }
    ]
}

LEVER_BOARD = [
    {
        "text": "Fullstack Engineer",
        "hostedUrl": "https://jobs.lever.co/acme/1",
        "categories": {"location": "Remote - India", "team": "Acme"},
        "descriptionPlain": "Node and React role",
        "additionalPlain": "Bonus points for Next.js",
    }
]

ASHBY_BOARD = {
    "jobs": [
        {
            "title": "Frontend Engineer",
            "companyName": "Acme",
            "jobUrl": "https://jobs.ashbyhq.com/acme/1",
            "location": "Bengaluru",
            "descriptionHtml": "<p>React and TypeScript</p>",
        }
    ]
}


def _mock_text(monkeypatch, payload):
    def fake_get(url, timeout=12.0):
        import json

        return json.dumps(payload)

    monkeypatch.setattr(job_sources, "_get_text", fake_get)


def test_greenhouse_fetcher(monkeypatch):
    _mock_text(monkeypatch, GH_BOARD)
    jobs = job_sources.fetch_greenhouse("https://boards.greenhouse.io/acme")
    assert len(jobs) == 1
    job = jobs[0]
    assert job.title == "Senior Frontend Engineer"
    assert job.location == "Pune, India"
    assert "React" in job.description
    assert job.source == "greenhouse"


def test_lever_fetcher(monkeypatch):
    _mock_text(monkeypatch, LEVER_BOARD)
    jobs = job_sources.fetch_lever("https://jobs.lever.co/acme")
    assert len(jobs) == 1
    assert jobs[0].title == "Fullstack Engineer"
    assert jobs[0].is_remote is True
    assert "Next.js" in jobs[0].description


def test_ashby_fetcher(monkeypatch):
    _mock_text(monkeypatch, ASHBY_BOARD)
    jobs = job_sources.fetch_ashby("https://jobs.ashbyhq.com/acme")
    assert len(jobs) == 1
    assert jobs[0].url == "https://jobs.ashbyhq.com/acme/1"


def test_detect_provider_and_candidates():
    assert job_sources.detect_provider("https://boards.greenhouse.io/acme") == "greenhouse"
    assert job_sources.detect_provider("https://example.com/careers") is None
    candidates = job_sources.career_page_candidates("acme.com")
    assert candidates[0] == "https://acme.com/careers"
    assert "https://acme.com/jobs" in candidates


def test_discover_sources_from_career_page_links(monkeypatch):
    html = """
    <html><body>
      <a href="https://boards.greenhouse.io/acme">Greenhouse</a>
    </body></html>
    """

    class FakeResp:
        status_code = 200
        text = html

    class FakeClient:
        def get_sync(self, url, timeout=None, headers=None):
            return FakeResp()

    monkeypatch.setattr(job_sources, "get_client", lambda: FakeClient())
    found = job_sources.discover_sources("acme.com", "Acme")
    assert found
    assert found[0]["provider"] == "greenhouse"
    assert found[0]["kind"] == "ats"


def test_fetch_career_page_json_ld(monkeypatch):
    html = """
    <html><body>
    <script type="application/ld+json">
    {"@type":"JobPosting","title":"Frontend Engineer",
     "url":"https://acme.com/jobs/frontend",
     "hiringOrganization":{"name":"Acme"},
     "jobLocation":{"address":{"addressLocality":"Pune"}},
     "description":"<p>React role</p>"}
    </script>
    </body></html>
    """
    monkeypatch.setattr(job_sources, "_get_text", lambda url, timeout=12.0: html)
    jobs = job_sources.fetch_career_page("https://acme.com/careers")
    assert len(jobs) == 1
    assert jobs[0].title == "Frontend Engineer"
    assert jobs[0].company == "Acme"
    assert jobs[0].location == "Pune"


def test_discover_sources_drops_unverified_guesses(monkeypatch):
    """A guessed board URL that does not answer must not become a source."""
    monkeypatch.setattr(job_sources, "_board_exists", lambda url, provider, timeout: False)
    monkeypatch.setattr(job_sources.ats_backends, "find_company", lambda name, limit=5: [])

    class FakeResp:
        status_code = 404
        text = ""

    class FakeClient:
        def get_sync(self, url, timeout=None, headers=None):
            return FakeResp()

    monkeypatch.setattr(job_sources, "get_client", lambda: FakeClient())
    found = job_sources.discover_sources("acme.com", "Acme")
    assert found == []


def test_board_exists_rejects_empty_boards(monkeypatch):
    class FakeResp:
        status_code = 200

        def __init__(self, payload):
            self._payload = payload

        def json(self):
            return self._payload

    class FakeClient:
        payload = []

        def get_sync(self, url, timeout=None, headers=None):
            return FakeResp(FakeClient.payload)

    monkeypatch.setattr(job_sources, "get_client", lambda: FakeClient())
    FakeClient.payload = []
    assert job_sources._board_exists("https://jobs.lever.co/acme", "lever", 1) is False

    FakeClient.payload = [{"text": "Engineer"}]
    assert job_sources._board_exists("https://jobs.lever.co/acme", "lever", 1) is True

    FakeClient.payload = {"jobs": []}
    assert job_sources._board_exists("https://boards.greenhouse.io/acme", "greenhouse", 1) is False

    FakeClient.payload = {"jobs": [{"title": "Engineer"}]}
    assert job_sources._board_exists("https://boards.greenhouse.io/acme", "greenhouse", 1) is True


@pytest.fixture()
def client():
    from backend.app.db import Base, engine, SessionLocal

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    app.dependency_overrides[get_db] = get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_scrape_status_endpoint(client):
    response = client.get("/scrape/status")
    assert response.status_code == 200
    payload = response.json()
    assert "running" in payload
    assert "sources" in payload
    assert "jobs" in payload


def test_sources_crud_and_toggle(client):
    from backend.app.db import SessionLocal

    db = SessionLocal()
    try:
        db.add(ScrapeSource(kind="ats", provider="greenhouse", name="Acme (greenhouse)", url="https://boards.greenhouse.io/acme"))
        db.commit()
        source_id = db.query(ScrapeSource).one().id
    finally:
        db.close()

    listing = client.get("/scrape/sources")
    assert listing.status_code == 200
    assert len(listing.json()) == 1

    patched = client.patch(f"/scrape/sources/{source_id}", json={"enabled": False})
    assert patched.status_code == 200
    assert patched.json()["enabled"] is False

    missing = client.patch("/scrape/sources/999999", json={"enabled": True})
    assert missing.status_code == 404


def test_delete_source(client):
    from backend.app.db import SessionLocal

    db = SessionLocal()
    try:
        db.add(ScrapeSource(kind="ats", provider="greenhouse", name="Doomed (greenhouse)", url="https://boards.greenhouse.io/doomed"))
        db.commit()
        source_id = db.query(ScrapeSource).one().id
    finally:
        db.close()

    deleted = client.delete(f"/scrape/sources/{source_id}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] == source_id
    assert client.get("/scrape/sources").json() == []

    missing = client.delete("/scrape/sources/999999")
    assert missing.status_code == 404


def test_import_sources(client):
    response = client.post(
        "/scrape/sources/import",
        json={
            "sources": [
                {"name": "Globex (lever)", "url": "https://jobs.lever.co/globex"},
                {"name": "Globex (lever)", "url": "https://jobs.lever.co/globex"},
            ]
        },
    )
    assert response.status_code == 200
    assert response.json()["added"] == 1
    assert response.json()["skipped"] == 1

    listing = client.get("/scrape/sources").json()
    assert listing[0]["kind"] == "ats"
    assert listing[0]["provider"] == "lever"


def test_run_scrape_records_run(monkeypatch, client):
    from backend.app.db import SessionLocal

    monkeypatch.setattr(scraper, "scrape_and_store", lambda **kwargs: {"inserted": 2, "sites": {"indeed": 2}, "errors": {}})

    db = SessionLocal()
    try:
        db.add(ScrapeSource(kind="ats", provider="greenhouse", name="Acme run", url="https://x.example"))
        db.commit()
    finally:
        db.close()

    monkeypatch.setattr(
        scraper.job_sources,
        "fetch_jobs",
        lambda url, provider=None, **kwargs: [],
    )

    summary = scraper.run_scrape(trigger="manual", include_portals=True, include_sources=True)
    assert summary["status"] == "completed"
    assert summary["inserted"] == 2

    db = SessionLocal()
    try:
        run = db.query(ScrapeRun).order_by(ScrapeRun.id.desc()).first()
        assert run is not None
        assert run.status == "completed"
        assert run.inserted == 2
    finally:
        db.close()


def test_scrape_source_stores_jobs(monkeypatch, client):
    from backend.app.db import SessionLocal

    db = SessionLocal()
    try:
        company = Company(name="Acme", normalized_name="acme", domain="acme.com")
        db.add(company)
        db.commit()
        source = ScrapeSource(
            kind="ats",
            provider="greenhouse",
            name="Acme jobs (greenhouse)",
            url="https://boards.greenhouse.io/acme",
            company_id=company.id,
        )
        db.add(source)
        db.commit()
        db.refresh(source)
        source_id = source.id
    finally:
        db.close()

    monkeypatch.setattr(
        scraper.job_sources,
        "fetch_jobs",
        lambda url, provider=None, **kwargs: [
            job_sources.ScrapedJob(
                title="Frontend Engineer",
                company="Acme",
                url="https://boards.greenhouse.io/acme/jobs/9",
                location="Pune",
                description="React",
                source="greenhouse",
                provider="greenhouse",
            )
        ],
    )

    db = SessionLocal()
    try:
        source = db.get(ScrapeSource, source_id)
        result = scraper.scrape_source(db, source)
        assert result["found"] == 1
        assert result["inserted"] == 1
        job = db.query(Job).one()
        assert job.scrape_source_id == source_id
        assert job.company_id is not None
    finally:
        db.close()


def test_list_runs_and_status_after_run(client):
    from backend.app.db import SessionLocal

    db = SessionLocal()
    try:
        run = ScrapeRun(
            status="completed",
            trigger="manual",
            inserted=3,
            found=5,
            started_at=datetime.now(timezone.utc),
        )
        db.add(run)
        db.commit()
        runs = scraper.list_runs(db)
        assert runs
        assert runs[0]["inserted"] == 3
        status = scraper.scrape_status(db)
        assert status["runs"]["total"] >= 1
        assert status["last_run"] is not None
    finally:
        db.close()


def test_source_validators_are_persisted(monkeypatch, client):
    """The validators a board hands out are stored so the next run can ask
    for a conditional GET."""
    from backend.app.db import SessionLocal
    from backend.app.services.http_client import HttpCapture

    class FakeClient:
        def seed_validators(self, payload):
            self.seeded = payload

        def capture(self):
            capture = HttpCapture()
            capture.validators = {
                "https://boards-api.greenhouse.io/v1/boards/acme/jobs": {
                    "etag": "W/\"abc\"",
                    "last_modified": None,
                }
            }

            class Ctx:
                def __enter__(self):
                    return capture

                def __exit__(self, *args):
                    return False

            return Ctx()

    monkeypatch.setattr(scraper, "get_client", lambda: FakeClient())
    monkeypatch.setattr(
        scraper.job_sources,
        "fetch_jobs",
        lambda url, provider=None, **kwargs: [
            job_sources.ScrapedJob(
                title="Frontend Engineer",
                company="Acme",
                url="https://boards.greenhouse.io/acme/jobs/9",
                location="Pune",
                description="React",
                source="greenhouse",
                provider="greenhouse",
            )
        ],
    )

    db = SessionLocal()
    try:
        source = ScrapeSource(
            kind="ats",
            provider="greenhouse",
            name="Acme validators",
            url="https://boards.greenhouse.io/acme",
        )
        db.add(source)
        db.commit()
        db.refresh(source)
        source_id = source.id

        result = scraper.scrape_source(db, source)
        assert result["status"] == "ok"

        db.expire_all()
        stored = db.get(ScrapeSource, source_id)
        assert stored.etag
        assert "abc" in stored.etag
    finally:
        db.close()


def test_missing_schema_columns_are_added():
    """A database that predates the ATS columns is patched on the spot."""
    from backend.app import db as db_module

    db_module._schema_ready = False
    try:
        assert db_module.ensure_schema() is True
        assert db_module._schema_ready is True
        assert db_module.schema_drift() == []
    finally:
        db_module._schema_ready = False


def test_schema_drift_is_reported_and_patched():
    """A missing column is detected and added without a manual migration."""
    from sqlalchemy import inspect, text

    from backend.app import db as db_module

    db_module._schema_ready = False
    try:
        with db_module.engine.begin() as conn:
            conn.execute(text("ALTER TABLE scrape_sources DROP COLUMN etag"))
        assert "scrape_sources.etag" in db_module.schema_drift()

        assert db_module.ensure_schema() is True
        assert db_module.schema_drift() == []
        columns = {c["name"] for c in inspect(db_module.engine).get_columns("scrape_sources")}
        assert "etag" in columns
    finally:
        db_module._schema_ready = False


def test_sources_phase_failure_does_not_fail_the_run(monkeypatch, client):
    """A broken sources phase is recorded, but the run still completes."""
    from backend.app.db import SessionLocal

    db = SessionLocal()
    try:
        db.add(ScrapeSource(kind="ats", provider="greenhouse", name="Broken", url="https://x.example"))
        db.commit()
    finally:
        db.close()

    monkeypatch.setattr(scraper, "scrape_and_store", lambda **kwargs: {"inserted": 1, "found": 2, "sites": {"indeed": 1}, "errors": {}})

    def boom(*args, **kwargs):
        raise RuntimeError("sources exploded")

    monkeypatch.setattr(scraper, "_scrape_sources_parallel", boom)

    summary = scraper.run_scrape(trigger="manual", include_portals=True, include_sources=True)
    assert summary["status"] == "completed"
    assert summary["inserted"] == 1
    assert summary["found"] == 2
    assert "sources" in summary["detail"]["errors"]

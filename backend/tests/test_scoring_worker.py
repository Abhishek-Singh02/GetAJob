"""Tests for the background scoring worker and the jobs-page scoring endpoints."""

import time
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from backend.app.db import Base, SessionLocal, engine
from backend.app.main import app
from backend.app.models import Document, Job, JobStatus
from backend.app.schemas import RoleFamily, ScoreOutput


@pytest.fixture(autouse=True)
def reset_schema():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client


def _seed_job(**kwargs) -> int:
    db = SessionLocal()
    try:
        defaults = dict(
            source="indeed",
            job_url="https://x/1",
            dedupe_hash="h1",
            title="Senior Frontend Engineer",
            company_name="Acme",
            location="Pune, India",
            description="React and TypeScript",
            status=JobStatus.NEW,
        )
        defaults.update(kwargs)
        job = Job(**defaults)
        db.add(job)
        db.commit()
        return job.id
    finally:
        db.close()


def _seed_profile(label: str = "resume_a", skills: list[str] | None = None) -> None:
    db = SessionLocal()
    try:
        existing = db.query(Document).filter(Document.label == label).first()
        if existing:
            existing.profile_json = {"skills": skills or ["react", "typescript"]}
        else:
            db.add(
                Document(
                    label=label,
                    profile_json={"skills": skills or ["react", "typescript"]},
                )
            )
        db.commit()
    finally:
        db.close()


def _fake_score():
    client = MagicMock()
    client.chat.completions.create.return_value = ScoreOutput(
        score=85,
        reason="Strong match",
        matched_keywords=["react", "typescript"],
        role_family=RoleFamily.FRONTEND,
        resume_choice="A",
        red_flags=[],
    )
    return client


def test_score_status_reports_pending_count(client):
    _seed_job()
    response = client.get("/jobs/score/status")
    assert response.status_code == 200
    payload = response.json()
    assert payload["running"] is False
    assert payload["pending"] == 1


def test_job_count_matches_filters(client):
    _seed_job()
    _seed_job(job_url="https://x/2", dedupe_hash="h2", status=JobStatus.SHORTLISTED)

    response = client.get("/jobs/count")
    assert response.status_code == 200
    assert response.json()["total"] == 2

    filtered = client.get("/jobs/count", params={"status": "shortlisted"})
    assert filtered.json()["total"] == 1


def test_score_endpoint_explains_rejections(client):
    _seed_profile()
    _seed_job(title="Senior Frontend Engineer", description="Cooking only")

    response = client.post("/jobs/score", params={"limit": 5})
    assert response.status_code == 200
    payload = response.json()
    assert payload["scored"] == 0
    assert payload["ignored"] == 1
    assert payload["reasons"]["keywords"] == 1


def test_score_endpoint_scores_matching_job(client, monkeypatch):
    import backend.app.services.matcher as matcher

    monkeypatch.setattr(matcher, "get_instructor_client", _fake_score)
    _seed_profile()

    job_id = _seed_job()

    response = client.post("/jobs/score", params={"limit": 5})
    assert response.status_code == 200
    payload = response.json()
    assert payload["scored"] == 1
    assert payload["ignored"] == 0

    db = SessionLocal()
    try:
        stored = db.get(Job, job_id)
        assert stored.score == 85
        assert stored.status == JobStatus.SHORTLISTED
    finally:
        db.close()


def test_start_scoring_scores_pending_jobs(client, monkeypatch):
    import backend.app.services.matcher as matcher
    import backend.app.services.scoring_worker as worker

    monkeypatch.setattr(matcher, "get_instructor_client", _fake_score)
    _seed_profile()

    _seed_job()
    _seed_job(job_url="https://x/2", dedupe_hash="h2")

    response = client.post("/jobs/score/start")
    assert response.status_code == 200
    assert response.json()["running"] is True

    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        status = client.get("/jobs/score/status").json()
        if not status["running"]:
            break
        time.sleep(0.1)

    status = client.get("/jobs/score/status").json()
    assert status["running"] is False
    assert status["scored"] == 2
    assert status["pending"] == 0
    assert worker.state()["errors"] == 0


def test_stop_scoring_is_idempotent(client):
    response = client.post("/jobs/score/stop")
    assert response.status_code == 200
    assert response.json()["running"] is False


def test_process_job_returns_ignored_reason():
    import backend.app.services.matcher as matcher

    _seed_profile()

    db = SessionLocal()
    try:
        job = Job(
            source="indeed",
            job_url="https://x/reason",
            dedupe_hash="h-reason",
            title="Senior Frontend Engineer",
            company_name="Acme",
            location="Bengaluru, India",
            description="React",
            status=JobStatus.NEW,
        )
        db.add(job)
        db.commit()
        job_id = job.id
    finally:
        db.close()

    result = matcher.process_job(job_id)
    assert result["outcome"] == "ignored"
    assert result["reason"] == "location"

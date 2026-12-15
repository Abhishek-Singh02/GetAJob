import pytest
from fastapi.testclient import TestClient

from backend.app.db import Base, engine, SessionLocal
from backend.app.main import app
from backend.app.models import Job, Contact, Company, JobStatus, Template


@pytest.fixture(autouse=True)
def reset_schema():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


@pytest.fixture()
def client(reset_schema):
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def seeded(reset_schema):
    db = SessionLocal()
    try:
        company = Company(name="Acme", normalized_name="acme")
        db.add(company)
        db.flush()
        contact = Contact(company_id=company.id, name="Priya Sharma", email="priya@acme.com", source="sheet")
        db.add(contact)
        job = Job(
            source="indeed",
            job_url="https://x/1",
            dedupe_hash="h1",
            title="Senior Frontend Engineer",
            company_name="Acme",
            location="Pune",
            description="React and TypeScript",
            matched_keywords=["react", "typescript"],
            score=88,
            status=JobStatus.SHORTLISTED,
            resume_choice="A",
        )
        db.add(job)
        tmpl = Template(
            name="app-frontend",
            role_family="frontend",
            kind="application",
            subject="Application for {{ job_title }} at {{ company }}",
            body_text="Hi {{ hr_first_name }}, I am {{ sender_name }} and I build {{ matched_keywords }}.",
        )
        db.add(tmpl)
        db.commit()
    finally:
        db.close()


def test_root(client):
    assert client.get("/").status_code == 200


def test_list_and_filter_jobs(client, seeded):
    r = client.get("/jobs")
    assert r.status_code == 200
    assert len(r.json()) == 1

    r = client.get("/jobs", params={"status": "shortlisted"})
    assert len(r.json()) == 1

    r = client.get("/jobs", params={"status": "ignored"})
    assert len(r.json()) == 0


def test_patch_job_shortlist_toggle(client, seeded):
    job_id = client.get("/jobs").json()[0]["id"]
    r = client.patch(f"/jobs/{job_id}", json={"status": "ignored", "resume_choice": "B"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ignored"
    assert body["resume_choice"] == "B"


def test_patch_job_invalid_status(client, seeded):
    job_id = client.get("/jobs").json()[0]["id"]
    r = client.patch(f"/jobs/{job_id}", json={"status": "bogus"})
    assert r.status_code == 400


def test_contacts_include_company_name(client, seeded):
    r = client.get("/contacts")
    assert r.status_code == 200
    data = r.json()
    assert data[0]["company_name"] == "Acme"


def test_template_crud_and_preview(client, seeded):
    tmpl_id = client.get("/templates").json()[0]["id"]
    r = client.patch(f"/templates/{tmpl_id}", json={"body_text": "Hello {{ hr_first_name }} at {{ company }}."})
    assert r.status_code == 200

    job_id = client.get("/jobs").json()[0]["id"]
    contact_id = client.get("/contacts").json()[0]["id"]

    r = client.post(
        f"/templates/{tmpl_id}/preview",
        json={"job_id": job_id, "contact_id": contact_id},
    )
    assert r.status_code == 200
    preview = r.json()
    assert "Senior Frontend Engineer" in preview["subject"]
    assert preview["body"] == "Hello Priya at Acme."

    r = client.post(
        "/templates",
        json={
            "name": "outreach",
            "role_family": "backend",
            "kind": "outreach",
            "subject": "Hi",
            "body_text": "Body",
        },
    )
    assert r.status_code == 201


def test_accounts_seeded(client):
    r = client.get("/accounts")
    assert r.status_code == 200
    labels = {a["label"] for a in r.json()}
    assert labels == {"A", "B"}


def test_stats(client, seeded):
    r = client.get("/stats")
    assert r.status_code == 200
    body = r.json()
    assert body["jobs_total"] >= 1
    assert "shortlisted" in body["by_status"]

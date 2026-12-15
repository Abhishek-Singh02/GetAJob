import pytest
from fastapi.testclient import TestClient

from backend.app.db import Base, engine, SessionLocal
from backend.app.main import app
from backend.app.models import Company, Contact, Email, EmailStatus, Job, JobStatus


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
        acme = Company(name="Acme Corp", normalized_name="acme corp", domain="acme.com")
        globex = Company(name="Globex", normalized_name="globex", domain="globex.com")
        db.add_all([acme, globex])
        db.flush()
        db.add_all(
            [
                Contact(
                    company_id=acme.id,
                    name="Priya",
                    email="priya@acme.com",
                    source="sheet",
                    email_valid=True,
                    status="new",
                ),
                Contact(
                    company_id=acme.id,
                    name="Rahul",
                    email="rahul@acme.com",
                    source="sheet",
                    email_valid=True,
                    status="new",
                ),
                Contact(
                    company_id=globex.id,
                    name="Neha",
                    email="neha@globex.com",
                    source="sheet",
                    email_valid=True,
                    status="new",
                ),
            ]
        )
        db.add(
            Job(
                source="indeed",
                job_url="https://x/1",
                dedupe_hash="h1",
                title="Senior Frontend Engineer",
                company_name="Acme Corp",
                company_id=acme.id,
                score=90,
                status=JobStatus.SHORTLISTED,
                resume_choice="A",
            )
        )
        db.commit()
        return {"acme": acme.id, "globex": globex.id}
    finally:
        db.close()


def test_companies_list_includes_sheet_companies(client, seeded):
    r = client.get("/companies")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 2
    names = {c["name"] for c in body["items"]}
    assert names == {"Acme Corp", "Globex"}
    acme = next(c for c in body["items"] if c["name"] == "Acme Corp")
    assert acme["contact_count"] == 2
    assert acme["valid_contact_count"] == 2
    assert acme["new_contact_count"] == 2
    assert acme["job_count"] == 1
    assert acme["shortlisted_jobs"] == 1


def test_companies_search_and_contacted_filters(client, seeded):
    r = client.get("/companies", params={"search": "glob"})
    assert r.json()["total"] == 1

    r = client.get("/companies", params={"contacted": "never"})
    assert r.json()["total"] == 2

    db = SessionLocal()
    try:
        contact = db.query(Contact).filter(Contact.email == "neha@globex.com").first()
        db.add(
            Email(
                contact_id=contact.id,
                account_label="B",
                subject="Hello",
                body="Hi",
                status=EmailStatus.SENT,
                kind="outreach",
            )
        )
        db.commit()
    finally:
        db.close()

    r = client.get("/companies", params={"contacted": "ever"})
    assert r.json()["total"] == 1
    r = client.get("/companies", params={"contacted": "never"})
    assert r.json()["total"] == 1


def test_company_summary_counts(client, seeded):
    r = client.get("/companies/summary")
    assert r.status_code == 200
    body = r.json()
    assert body["companies_total"] == 2
    assert body["contacts_total"] == 3
    assert body["valid_contacts"] == 3
    assert body["new_contacts"] == 3


def test_get_company_detail(client, seeded):
    r = client.get(f"/companies/{seeded['acme']}")
    assert r.status_code == 200
    assert r.json()["contact_count"] == 2

    r = client.get("/companies/99999")
    assert r.status_code == 404

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from backend.app.db import Base, engine, SessionLocal
from backend.app.main import app
from backend.app.models import (
    Account,
    Company,
    Contact,
    Email,
    EmailStatus,
    Job,
    JobStatus,
    Suppression,
)
from backend.app.services.timeutil import now_local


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

        contact = Contact(
            company_id=acme.id,
            name="Priya",
            email="priya@acme.com",
            source="sheet",
            email_valid=True,
            status="new",
        )
        bad = Contact(
            company_id=globex.id,
            name="Ravi",
            email="ravi@globex.com",
            source="sheet",
            email_valid=False,
            status="new",
        )
        db.add_all([contact, bad])
        db.flush()

        account_a = db.query(Account).filter(Account.label == "A").first()
        account_b = db.query(Account).filter(Account.label == "B").first()
        account_a.sent_total = 3
        account_b.sent_total = 5
        account_b.paused = True
        account_b.paused_reason = "bounce rate 9% over last 20 sends"

        db.add_all(
            [
                Job(
                    source="indeed",
                    job_url="https://x/1",
                    dedupe_hash="h1",
                    title="Senior Frontend Engineer",
                    company_name="Acme Corp",
                    company_id=acme.id,
                    score=90,
                    status=JobStatus.SHORTLISTED,
                ),
                Job(
                    source="indeed",
                    job_url="https://x/2",
                    dedupe_hash="h2",
                    title="React Developer",
                    company_name="Elsewhere",
                    status=JobStatus.NEW,
                ),
                Job(
                    source="indeed",
                    job_url="https://x/3",
                    dedupe_hash="h3",
                    title="Java Backend",
                    company_name="Elsewhere",
                    status=JobStatus.IGNORED,
                ),
            ]
        )

        db.add(
            Email(
                contact_id=contact.id,
                account_label="B",
                subject="Hello Acme",
                body="Hi",
                status=EmailStatus.SENT,
                kind="outreach",
                sent_at=now_local({}).replace(tzinfo=None),
            )
        )
        db.add(
            Email(
                contact_id=bad.id,
                account_label="B",
                subject="Hello Globex",
                body="Hi",
                status=EmailStatus.BOUNCED,
                kind="outreach",
                sent_at=now_local({}).replace(tzinfo=None),
            )
        )
        db.add(Suppression(email="ravi@globex.com", reason="bounce"))
        db.commit()
        return {"acme": acme.id, "globex": globex.id, "contact": contact.id, "bad": bad.id}
    finally:
        db.close()


def test_overview_returns_campaign_snapshot(client, seeded):
    r = client.get("/overview")
    assert r.status_code == 200
    body = r.json()

    assert body["jobs"]["total"] == 3
    assert body["jobs"]["shortlisted"] == 1
    assert body["jobs"]["awaiting_score"] == 1
    assert body["contacts"]["total"] == 2
    assert body["contacts"]["valid"] == 1
    assert body["contacts"]["invalid"] == 1
    assert body["companies"]["total"] == 2
    assert body["companies"]["touched"] == 2
    assert body["emails"]["total"] == 2
    assert body["emails"]["sent"] == 1
    assert body["emails"]["bounced"] == 1
    assert body["suppressions"] == 1


def test_overview_reports_paused_account_as_action_item(client, seeded):
    body = client.get("/overview").json()
    paused = [a for a in body["accounts"] if a["label"] == "B"]
    assert paused[0]["paused"] is True
    item_ids = {item["id"] for item in body["action_items"]}
    assert "account-paused-B" in item_ids
    critical = [item for item in body["action_items"] if item["severity"] == "critical"]
    assert any(item["id"] == "account-paused-B" for item in critical)


def test_overview_flags_jobs_awaiting_score(client, seeded):
    body = client.get("/overview").json()
    item_ids = {item["id"] for item in body["action_items"]}
    assert "jobs-awaiting-score" in item_ids
    assert body["funnel"]["jobs"][0] == {"stage": "Scraped", "value": 3}


def test_overview_trend_has_one_point_per_day(client, seeded):
    body = client.get("/overview").json()
    assert len(body["trend"]) == 14
    assert body["trend"][-1]["sent"] == 1
    assert body["trend"][-1]["bounced"] == 1


def test_overview_campaign_state_reads_config(client, seeded):
    body = client.get("/overview").json()
    assert body["campaign"]["enabled"] is False
    assert body["campaign"]["companies_per_day"] == 10
    assert body["campaign"]["allowlist_restricted"] is False
    assert body["campaign"]["allowlist_size"] == 0


def test_overview_lists_recent_activity(client, seeded):
    body = client.get("/overview").json()
    assert len(body["recent_activity"]) == 2
    subjects = {item["subject"] for item in body["recent_activity"]}
    assert subjects == {"Hello Acme", "Hello Globex"}

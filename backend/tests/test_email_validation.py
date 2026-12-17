import pytest
from fastapi.testclient import TestClient

from backend.app.db import Base, engine, SessionLocal
from backend.app.main import app
from backend.app.models import Company, Contact, ContactStatus, Suppression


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
        acme = Company(name="Acme Corp", normalized_name="acme corp", domain="gmail.com")
        db.add(acme)
        db.flush()
        db.add_all(
            [
                Contact(
                    company_id=acme.id,
                    name="Priya",
                    email="priya@acme.com",
                    source="sheet",
                    email_valid=True,
                    mx_ok=True,
                    status=ContactStatus.NEW,
                ),
                Contact(
                    company_id=acme.id,
                    name="Bad",
                    email="not-an-email",
                    source="sheet",
                    email_valid=True,
                    mx_ok=True,
                    status=ContactStatus.NEW,
                ),
                Contact(
                    company_id=acme.id,
                    name="Novalid",
                    email="novalid@nonexistentdomain12345.com",
                    source="sheet",
                    email_valid=True,
                    mx_ok=True,
                    status=ContactStatus.NEW,
                ),
            ]
        )
        db.commit()
        return {"acme": acme.id}
    finally:
        db.close()


def test_validate_contacts_marks_invalid(client, seeded):
    r = client.post("/contacts/validate", params={"unvalidated_only": "true", "limit": 10})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] == 3
    assert body["validated"] == 2   # syntax-valid: priya + novalid
    assert body["invalid"] == 1     # not-an-email fails syntax

    db = SessionLocal()
    try:
        bad = db.query(Contact).filter(Contact.email == "not-an-email").first()
        assert bad.email_valid is False
        assert bad.validated_at is not None

        novalid = db.query(Contact).filter(Contact.email == "novalid@nonexistentdomain12345.com").first()
        assert novalid.email_valid is True   # syntax OK
        assert novalid.mx_ok is False        # but no MX record
        assert novalid.validated_at is not None

        good = db.query(Contact).filter(Contact.email == "priya@acme.com").first()
        assert good.email_valid is True
        assert good.validated_at is not None
    finally:
        db.close()


def test_validate_marks_bounced_contact_invalid(client, seeded):
    db = SessionLocal()
    try:
        db.add(Suppression(email="priya@acme.com", reason="bounce"))
        db.commit()
    finally:
        db.close()

    r = client.post("/contacts/validate", params={"unvalidated_only": "true", "limit": 10})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["invalid"] >= 1

    db = SessionLocal()
    try:
        bounced = db.query(Contact).filter(Contact.email == "priya@acme.com").first()
        assert bounced.email_valid is False
        assert bounced.mx_ok is False
        assert bounced.validated_at is not None
    finally:
        db.close()


def test_queue_skips_invalid_contacts(client, seeded):
    from backend.app.services.queue import build_queue
    from backend.app.models import Account

    CONFIG = {
        "sending": {"timezone": "Asia/Kolkata", "window": "00:00-23:59", "days": []},
        "accounts": {
            "A": {"ramp": {"days_1_3": 10, "week_3_plus": 40}},
            "B": {"ramp": {"days_1_3": 8, "week_4_plus": 30}},
        },
        "queue": {"max_contacts_per_company": 2, "allowed_contact_emails": []},
    }

    db = SessionLocal()
    try:
        existing = {a.label for a in db.query(Account).all()}
        if "A" not in existing:
            db.add(Account(label="A", address="a@example.com", started_on=None, daily_cap_override=10))
        if "B" not in existing:
            db.add(Account(label="B", address="b@example.com", started_on=None, daily_cap_override=10))
        db.commit()
        result = build_queue(db, CONFIG)
        # Only priya@acme.com is valid; the other two contacts should be skipped.
        assert len(result.created) == 1
        assert result.created[0]["contact_email"] == "priya@acme.com"
    finally:
        db.close()

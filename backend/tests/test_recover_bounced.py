import pytest
from fastapi.testclient import TestClient

from backend.app.db import Base, engine, SessionLocal
from backend.app.main import app
from backend.app.models import Company, Contact, ContactStatus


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
def _seed_bounced():
    db = SessionLocal()
    try:
        acme = Company(name="Acme Corp", normalized_name="acme corp", domain="acme.com")
        db.add(acme)
        db.flush()
        db.add_all(
            [
                Contact(
                    company_id=acme.id,
                    name="Priya",
                    email="priya@acme.com",
                    source="sheet",
                    email_valid=False,
                    mx_ok=False,
                    status=ContactStatus.BOUNCED,
                ),
                Contact(
                    company_id=acme.id,
                    name="Ravi",
                    email="ravi@acme.com",
                    source="sheet",
                    email_valid=False,
                    mx_ok=False,
                    status=ContactStatus.BOUNCED,
                ),
                # no domain -> skipped
                Contact(
                    company_id=None,
                    name="Orphan",
                    email="orphan@acme.com",
                    source="sheet",
                    email_valid=False,
                    mx_ok=False,
                    status=ContactStatus.BOUNCED,
                ),
                # already valid, should not be touched
                Contact(
                    company_id=acme.id,
                    name="Maya",
                    email="maya@acme.com",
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


def _patch_find(monkeypatch, emails):
    monkeypatch.setattr(
        "backend.app.api.contacts.career_pages.find_emails_for_domain",
        lambda domain: emails,
    )
    monkeypatch.setattr(
        "backend.app.api.contacts.resolver.validate_email_address",
        lambda email: (False, False, "bad") if "not-an-email" in email else (True, True, None),
    )


def test_recover_bounced_creates_contacts(client, _seed_bounced, monkeypatch):
    _patch_find(monkeypatch, ["hr@acme.com", "recruiting@acme.com", "jobs@acme.com"])
    r = client.post("/contacts/recover-bounced", params={"limit": 10})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["processed"] == 3
    assert body["recovered"] == 3   # Priya's 3 stored; Ravi's deduped away

    db = SessionLocal()
    try:
        recovered = (
            db.query(Contact)
            .filter(Contact.email.in_(["hr@acme.com", "recruiting@acme.com", "jobs@acme.com"]))
            .all()
        )
        assert len(recovered) == 3
        for c in recovered:
            assert c.status == ContactStatus.NEW
            assert c.source == "career_page"
            assert c.email_valid is True
            assert c.mx_ok is True
            assert c.company_id is not None
    finally:
        db.close()


def test_recover_bounced_respects_limit(client, _seed_bounced, monkeypatch):
    _patch_find(monkeypatch, ["hr@acme.com", "recruiting@acme.com", "jobs@acme.com"])
    r = client.post("/contacts/recover-bounced", params={"limit": 1})
    assert r.status_code == 200
    body = r.json()
    assert body["processed"] == 1

    db = SessionLocal()
    try:
        recovered = db.query(Contact).filter(Contact.source == "career_page").all()
        assert len(recovered) == 3   # one contact -> 3 emails stored
    finally:
        db.close()


def test_recover_bounced_no_domain_skipped(client, _seed_bounced, monkeypatch):
    _patch_find(monkeypatch, ["hr@acme.com"])
    r = client.post("/contacts/recover-bounced", params={"limit": 10})
    assert r.status_code == 200
    body = r.json()
    details_by_email = {d["email"]: d for d in body["details"] if "email" in d}
    assert details_by_email["orphan@acme.com"]["skipped"] == "no domain"
    assert details_by_email["orphan@acme.com"]["recovered"] == 0


def test_recover_bounced_invalid_emails_skipped(client, _seed_bounced, monkeypatch):
    _patch_find(monkeypatch, ["not-an-email", "hr@acme.com"])
    r = client.post("/contacts/recover-bounced", params={"limit": 10})
    assert r.status_code == 200
    body = r.json()
    assert body["recovered"] == 1   # only hr@acme.com valid

    db = SessionLocal()
    try:
        assert (
            db.query(Contact).filter(Contact.email == "hr@acme.com").first()
        ) is not None
        assert (
            db.query(Contact).filter(Contact.email == "not-an-email").first()
        ) is None
    finally:
        db.close()


def test_recover_bounced_company_filter(client, _seed_bounced, monkeypatch):
    _patch_find(monkeypatch, ["hr@acme.com"])
    r = client.post(
        "/contacts/recover-bounced", params={"company": "Nope Corp", "limit": 10}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["processed"] == 0
    assert body["recovered"] == 0

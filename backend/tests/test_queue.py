import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.models import (
    Account,
    Base,
    Company,
    Contact,
    ContactStatus,
    Email,
    EmailStatus,
    Job,
    JobStatus,
    Suppression,
)
from backend.app.services import queue as queue_service

engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
Session = sessionmaker(bind=engine)

CONFIG = {
    "sending": {"timezone": "Asia/Kolkata", "window": "00:00-23:59", "days": []},
    "accounts": {
        "A": {"ramp": {"days_1_3": 10, "week_3_plus": 40}},
        "B": {"ramp": {"days_1_3": 8, "week_4_plus": 30}},
    },
    "queue": {"max_contacts_per_company": 2, "max_per_company_per_day": 1},
}


@pytest.fixture(autouse=True)
def setup():
    Base.metadata.create_all(bind=engine)
    db = Session()
    db.add_all([Account(label="A", address="a@x.com", role="targeted"),
                Account(label="B", address="b@x.com", role="bulk")])
    db.commit()
    db.close()
    yield
    Base.metadata.drop_all(bind=engine)


def _seed_company_with_contact(db, name="Acme", email="hr@acme.com", **job_kw):
    company = Company(name=name, normalized_name=name.lower())
    db.add(company)
    db.flush()
    contact = Contact(company_id=company.id, name="HR", email=email, source="sheet",
                      email_valid=True, status=ContactStatus.NEW)
    db.add(contact)
    job = Job(source="indeed", job_url=f"u-{name}", dedupe_hash=f"h-{name}",
              title="Frontend Engineer", company_name=name, company_id=company.id,
              score=job_kw.get("score", 90), status=JobStatus.SHORTLISTED,
              resume_choice="A", matched_keywords=["react"])
    db.add(job)
    db.commit()
    return company, contact, job


def test_build_creates_application_for_shortlisted_job():
    db = Session()
    _seed_company_with_contact(db)
    result = queue_service.build_queue(db, CONFIG)
    assert len(result.created) == 1
    item = result.created[0]
    assert item["account"] == "A"
    assert item["kind"] == "application"
    assert item["contact_email"] == "hr@acme.com"
    emails = db.query(Email).all()
    assert len(emails) == 1
    assert emails[0].status.value == "queued"
    db.close()


def test_suppressed_contact_skipped():
    db = Session()
    _, contact, _ = _seed_company_with_contact(db, email="hr@acme.com")
    db.add(Suppression(email="hr@acme.com", reason="unsubscribe"))
    db.commit()
    result = queue_service.build_queue(db, CONFIG)
    assert result.created == []
    assert db.query(Email).count() == 0
    db.close()


def test_one_email_per_company_per_day():
    db = Session()
    company, contact1, _ = _seed_company_with_contact(db)
    db.add(Contact(company_id=company.id, name="HR2", email="hr2@acme.com",
                   source="sheet", email_valid=True, status=ContactStatus.NEW))
    db.commit()
    result = queue_service.build_queue(db, CONFIG)
    # Both contacts exist but only one email (same company, same day) for A.
    assert len([c for c in result.created if c["account"] == "A"]) == 1
    db.close()


def test_contact_locked_to_other_account_skipped():
    db = Session()
    company, contact, _ = _seed_company_with_contact(db)
    contact.assigned_account = "A"
    contact.status = ContactStatus.NEW
    db.commit()
    # Remove job so B is only candidate path; contact locked to A must be skipped by B.
    db.query(Job).delete()
    db.commit()
    result = queue_service.build_queue(db, CONFIG)
    assert result.created == []
    assert result.skipped.get("locked_to_other_account", 0) >= 1
    db.close()


def test_outreach_for_sheet_contact_without_job():
    db = Session()
    company = Company(name="Beta", normalized_name="beta")
    db.add(company)
    db.flush()
    db.add(Contact(company_id=company.id, name="HR", email="hr@beta.com",
                   source="sheet", email_valid=True, status=ContactStatus.NEW))
    db.commit()
    result = queue_service.build_queue(db, CONFIG)
    assert len(result.created) == 1
    assert result.created[0]["account"] == "B"
    assert result.created[0]["kind"] == "outreach"
    db.close()


def test_allowlist_blocks_recipients_not_on_the_list():
    db = Session()
    _seed_company_with_contact(db, email="hr@acme.com")
    config = {**CONFIG, "queue": {**CONFIG["queue"], "allowed_contact_emails": ["me@mine.com"]}}
    result = queue_service.build_queue(db, config)
    assert result.created == []
    assert result.skipped.get("not_allowed", 0) >= 1
    assert db.query(Email).count() == 0
    db.close()


def test_allowlist_permits_listed_recipients():
    db = Session()
    _seed_company_with_contact(db, email="hr@acme.com")
    config = {**CONFIG, "queue": {**CONFIG["queue"], "allowed_contact_emails": ["HR@Acme.com"]}}
    result = queue_service.build_queue(db, config)
    assert len(result.created) == 1
    assert result.created[0]["contact_email"] == "hr@acme.com"
    db.close()


def test_allowlist_blocks_outreach_path_too():
    db = Session()
    company = Company(name="Beta", normalized_name="beta")
    db.add(company)
    db.flush()
    db.add(Contact(company_id=company.id, name="HR", email="hr@beta.com",
                   source="sheet", email_valid=True, status=ContactStatus.NEW))
    db.commit()
    config = {**CONFIG, "queue": {**CONFIG["queue"], "allowed_contact_emails": ["me@mine.com"]}}
    result = queue_service.build_queue(db, config)
    assert result.created == []
    assert result.skipped.get("not_allowed", 0) >= 1
    db.close()


CAMPAIGN_CONFIG = {
    **CONFIG,
    "queue": {
        **CONFIG["queue"],
        "sheet_campaign": {
            "enabled": True,
            "companies_per_day": 2,
            "contacts_per_company_per_day": 1,
        },
    },
}


def _seed_sheet_company(db, name, email):
    company = Company(name=name, normalized_name=name.lower())
    db.add(company)
    db.flush()
    db.add(Contact(company_id=company.id, name="HR", email=email, source="sheet",
                   email_valid=True, status=ContactStatus.NEW))
    db.commit()
    return company


def test_sheet_campaign_limits_companies_per_day():
    db = Session()
    for i in range(4):
        _seed_sheet_company(db, f"Company{i}", f"hr@company{i}.com")
    db.commit()
    result = queue_service.build_queue(db, CAMPAIGN_CONFIG)
    assert len(result.created) == 2
    companies = {c["company"] for c in result.created}
    assert len(companies) == 2
    db.close()


def test_sheet_campaign_one_contact_per_company_per_day():
    db = Session()
    company = _seed_sheet_company(db, "Solo", "hr@solo.com")
    db.add(Contact(company_id=company.id, name="HR2", email="hr2@solo.com",
                   source="sheet", email_valid=True, status=ContactStatus.NEW))
    db.commit()
    result = queue_service.build_queue(db, CAMPAIGN_CONFIG)
    assert len(result.created) == 1
    assert result.created[0]["contact_email"] == "hr@solo.com"
    db.close()


def test_sheet_campaign_prefers_never_contacted_companies():
    db = Session()
    contacted = _seed_sheet_company(db, "Old", "hr@old.com")
    contact = db.query(Contact).filter(Contact.email == "hr@old.com").first()
    db.add(
        Email(
            contact_id=contact.id,
            account_label="B",
            subject="Hi",
            body="Hi",
            status=EmailStatus.SENT,
            kind="outreach",
        )
    )
    db.commit()
    _seed_sheet_company(db, "Fresh", "hr@fresh.com")
    db.commit()

    result = queue_service.build_queue(db, CAMPAIGN_CONFIG)
    companies = {c["company"] for c in result.created}
    assert "Fresh" in companies
    db.close()


def test_sheet_campaign_does_not_repeat_company_already_contacted_today():
    db = Session()
    company = _seed_sheet_company(db, "Today", "hr@today.com")
    contact = db.query(Contact).filter(Contact.email == "hr@today.com").first()
    db.add(
        Email(
            contact_id=contact.id,
            account_label="B",
            subject="Hi",
            body="Hi",
            status=EmailStatus.SENT,
            kind="outreach",
        )
    )
    db.commit()
    result = queue_service.build_queue(db, CAMPAIGN_CONFIG)
    assert result.created == []
    db.close()

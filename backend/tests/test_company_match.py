import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.models import (
    Base,
    Company,
    Contact,
    ContactStatus,
    Job,
    JobStatus,
    ScrapeSource,
)
from backend.app.services.company_match import link_jobs_to_companies, match_job_company

engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
Session = sessionmaker(bind=engine)


@pytest.fixture
def db():
    Base.metadata.create_all(bind=engine)
    session = Session()
    yield session
    session.close()
    Base.metadata.drop_all(bind=engine)


def _company(db, name, domain=None):
    company = Company(name=name, normalized_name=name.lower(), domain=domain)
    db.add(company)
    db.flush()
    return company


def _job(db, company_name, url, source_id=None):
    job = Job(
        source="indeed",
        job_url=url,
        dedupe_hash=f"h-{url}",
        title="Frontend Engineer",
        company_name=company_name,
        scrape_source_id=source_id,
        status=JobStatus.SHORTLISTED,
    )
    db.add(job)
    db.flush()
    return job


def test_source_company_link_wins(db):
    company = _company(db, "Acme")
    source = ScrapeSource(name="Acme Careers", kind="career_page", company_id=company.id)
    db.add(source)
    db.flush()
    job = _job(db, "Acme Corp", "https://boards.example.com/1", source_id=source.id)
    company_id, reason = match_job_company(db, job)
    assert company_id == company.id
    assert reason == "source"


def test_exact_normalized_name_matches(db):
    company = _company(db, "Acme Technologies")
    job = _job(db, "Acme", "https://jobs.example.com/1")
    company_id, reason = match_job_company(db, job)
    assert company_id == company.id
    assert reason == "name"


def test_job_url_domain_matches_company_domain(db):
    company = _company(db, "Acme", domain="acme.com")
    job = _job(db, "Something Else", "https://careers.acme.com/jobs/1")
    company_id, reason = match_job_company(db, job)
    assert company_id == company.id
    assert reason == "domain"


def test_unrelated_job_is_not_linked(db):
    _company(db, "Acme", domain="acme.com")
    job = _job(db, "Globex", "https://careers.globex.com/jobs/1")
    company_id, reason = match_job_company(db, job)
    assert company_id is None
    assert reason == "none"


def test_link_jobs_to_companies_backfills_unlinked_jobs(db):
    company = _company(db, "Acme", domain="acme.com")
    job = _job(db, "Globex", "https://careers.acme.com/jobs/1")
    db.commit()
    result = link_jobs_to_companies(db)
    assert result["linked"] == 1
    db.refresh(job)
    assert job.company_id == company.id


def test_link_jobs_is_idempotent(db):
    _company(db, "Acme", domain="acme.com")
    _job(db, "Globex", "https://careers.acme.com/jobs/1")
    db.commit()
    assert link_jobs_to_companies(db)["linked"] == 1
    assert link_jobs_to_companies(db)["linked"] == 0

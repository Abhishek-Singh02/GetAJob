"""Company list API: the imported HR sheet's companies with per-company stats."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from backend.app.api.deps import get_db
from backend.app.config import config_yaml
from backend.app.models import Company, Contact, ContactStatus, Email, EmailStatus, Job, JobStatus
from backend.app.schemas import CompanyListOut, CompanyOut
from backend.app.services.timeutil import now_local

router = APIRouter(prefix="/companies", tags=["companies"])

_SORTS = {
    "name": Company.name,
    "contact_count": None,
    "emails_today": None,
    "last_contacted_at": None,
}


def _day_start(config: dict) -> datetime:
    return now_local(config).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)


@router.get("", response_model=CompanyListOut)
def list_companies(
    search: str | None = Query(None),
    domain: str | None = Query(None),
    contacted: str | None = Query(None, pattern="^(today|ever|never)$"),
    sort: str = Query("name"),
    limit: int = Query(50, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    """List sheet companies with contact/email counts and campaign state."""
    config = config_yaml
    start = _day_start(config)

    query = db.query(Company)
    if search:
        query = query.filter(Company.name.ilike(f"%{search}%"))
    if domain:
        query = query.filter(Company.domain.ilike(f"%{domain}%"))

    contacted_companies = db.query(Contact.company_id).join(
        Email, Email.contact_id == Contact.id
    )
    if contacted == "today":
        query = query.filter(
            Company.id.in_(
                contacted_companies.filter(Email.created_at >= start)
            )
        )
    elif contacted == "never":
        query = query.filter(
            ~Company.id.in_(
                contacted_companies.filter(Email.created_at.isnot(None))
            )
        )
    elif contacted == "ever":
        query = query.filter(
            Company.id.in_(
                contacted_companies.filter(Email.created_at.isnot(None))
            )
        )

    total = query.count()

    if sort == "contact_count":
        query = query.outerjoin(Contact, Contact.company_id == Company.id).order_by(
            func.count(Contact.id).desc().nullslast(), Company.name.asc()
        )
    else:
        query = query.order_by(Company.name.asc())

    rows = query.offset(offset).limit(limit).all()
    companies = [c for c in rows]
    company_ids = [c.id for c in companies]

    contact_stats = _contact_stats(db, company_ids)
    email_stats = _email_stats(db, company_ids, start)
    job_stats = _job_stats(db, company_ids)

    items = []
    for company in companies:
        c = contact_stats.get(company.id, {})
        e = email_stats.get(company.id, {})
        j = job_stats.get(company.id, {})
        items.append(
            CompanyOut(
                id=company.id,
                name=company.name,
                normalized_name=company.normalized_name,
                domain=company.domain,
                notes=company.notes,
                contact_count=c.get("total", 0),
                valid_contact_count=c.get("valid", 0),
                queued_count=c.get("queued", 0),
                sent_count=c.get("sent", 0),
                replied_count=c.get("replied", 0),
                bounced_count=c.get("bounced", 0),
                new_contact_count=c.get("new", 0),
                contacted_today=e.get("today", 0),
                emails_today=e.get("today", 0),
                last_contacted_at=e.get("last_contacted_at"),
                job_count=j.get("total", 0),
                shortlisted_jobs=j.get("shortlisted", 0),
            )
        )

    return CompanyListOut(total=total, items=items)


@router.get("/summary")
def company_summary(db: Session = Depends(get_db)):
    """Campaign summary for the dashboard header."""
    config = config_yaml
    start = _day_start(config)
    total_companies = db.query(func.count(Company.id)).scalar() or 0
    total_contacts = db.query(func.count(Contact.id)).scalar() or 0
    valid_contacts = (
        db.query(func.count(Contact.id)).filter(Contact.email_valid.is_(True)).scalar() or 0
    )
    new_contacts = (
        db.query(func.count(Contact.id)).filter(Contact.status == ContactStatus.NEW).scalar() or 0
    )
    emails_today = (
        db.query(func.count(Email.id))
        .join(Contact, Email.contact_id == Contact.id)
        .filter(Email.created_at >= start)
        .scalar()
        or 0
    )
    sent_today = (
        db.query(func.count(Email.id))
        .join(Contact, Email.contact_id == Contact.id)
        .filter(Email.status == EmailStatus.SENT, Email.sent_at >= start)
        .scalar()
        or 0
    )
    companies_today = (
        db.query(func.count(func.distinct(Contact.company_id)))
        .join(Email, Email.contact_id == Contact.id)
        .filter(Email.created_at >= start)
        .scalar()
        or 0
    )
    companies_touched = (
        db.query(func.count(func.distinct(Contact.company_id)))
        .join(Email, Email.contact_id == Contact.id)
        .scalar()
        or 0
    )
    return {
        "companies_total": total_companies,
        "contacts_total": total_contacts,
        "valid_contacts": valid_contacts,
        "new_contacts": new_contacts,
        "companies_touched": companies_touched,
        "companies_today": companies_today,
        "emails_today": emails_today,
        "sent_today": sent_today,
    }


@router.get("/{company_id}", response_model=CompanyOut)
def get_company(company_id: int, db: Session = Depends(get_db)):
    company = db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")
    start = _day_start(config_yaml)
    c = _contact_stats(db, [company_id]).get(company_id, {})
    e = _email_stats(db, [company_id], start).get(company_id, {})
    j = _job_stats(db, [company_id]).get(company_id, {})
    return CompanyOut(
        id=company.id,
        name=company.name,
        normalized_name=company.normalized_name,
        domain=company.domain,
        notes=company.notes,
        contact_count=c.get("total", 0),
        valid_contact_count=c.get("valid", 0),
        queued_count=c.get("queued", 0),
        sent_count=c.get("sent", 0),
        replied_count=c.get("replied", 0),
        bounced_count=c.get("bounced", 0),
        new_contact_count=c.get("new", 0),
        contacted_today=e.get("today", 0),
        emails_today=e.get("today", 0),
        last_contacted_at=e.get("last_contacted_at"),
        job_count=j.get("total", 0),
        shortlisted_jobs=j.get("shortlisted", 0),
    )


def _contact_stats(db: Session, company_ids: list[int]) -> dict[int, dict]:
    if not company_ids:
        return {}
    rows = (
        db.query(
            Contact.company_id,
            func.count(Contact.id),
            func.sum(case((Contact.email_valid.is_(True), 1), else_=0)),
            func.sum(case((Contact.status == ContactStatus.NEW, 1), else_=0)),
            func.sum(case((Contact.status == ContactStatus.QUEUED, 1), else_=0)),
            func.sum(case((Contact.status == ContactStatus.SENT, 1), else_=0)),
            func.sum(case((Contact.status == ContactStatus.REPLIED, 1), else_=0)),
            func.sum(case((Contact.status == ContactStatus.BOUNCED, 1), else_=0)),
        )
        .filter(Contact.company_id.in_(company_ids))
        .group_by(Contact.company_id)
        .all()
    )
    out: dict[int, dict] = {}
    for cid, total, valid, new, queued, sent, replied, bounced in rows:
        out[cid] = {
            "total": total or 0,
            "valid": valid or 0,
            "new": new or 0,
            "queued": queued or 0,
            "sent": sent or 0,
            "replied": replied or 0,
            "bounced": bounced or 0,
        }
    return out


def _email_stats(db: Session, company_ids: list[int], start: datetime) -> dict[int, dict]:
    if not company_ids:
        return {}
    rows = (
        db.query(
            Contact.company_id,
            func.count(Email.id),
            func.sum(case((Email.created_at >= start, 1), else_=0)),
            func.max(Email.sent_at),
        )
        .join(Contact, Email.contact_id == Contact.id)
        .filter(Contact.company_id.in_(company_ids))
        .group_by(Contact.company_id)
        .all()
    )
    out: dict[int, dict] = {}
    for cid, total, today, last_at in rows:
        out[cid] = {
            "total": total or 0,
            "today": today or 0,
            "last_contacted_at": last_at,
        }
    return out


def _job_stats(db: Session, company_ids: list[int]) -> dict[int, dict]:
    if not company_ids:
        return {}
    rows = (
        db.query(
            Job.company_id,
            func.count(Job.id),
            func.sum(case((Job.status == JobStatus.SHORTLISTED, 1), else_=0)),
        )
        .filter(Job.company_id.in_(company_ids))
        .group_by(Job.company_id)
        .all()
    )
    out: dict[int, dict] = {}
    for cid, total, shortlisted in rows:
        out[cid] = {"total": total or 0, "shortlisted": shortlisted or 0}
    return out

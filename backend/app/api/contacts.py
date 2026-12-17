from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.api.deps import get_db
from backend.app.models import Company, Contact, ContactStatus, Suppression
from backend.app.schemas import ContactOut
from backend.app.services import career_pages, resolver
from backend.app.services.timeutil import now_local
from backend.app.config import config_yaml

router = APIRouter(prefix="/contacts", tags=["contacts"])


def _to_out(contact: Contact, company_name: str | None) -> ContactOut:
    return ContactOut(
        id=contact.id,
        company_id=contact.company_id,
        company_name=company_name,
        name=contact.name,
        email=contact.email,
        role_title=contact.role_title,
        email_valid=bool(contact.email_valid),
        mx_ok=bool(contact.mx_ok),
        is_role_address=bool(contact.is_role_address),
        validated_at=contact.validated_at,
        source=contact.source,
        assigned_account=contact.assigned_account,
        status=contact.status.value if hasattr(contact.status, "value") else contact.status,
    )


@router.get("", response_model=list[ContactOut])
def list_contacts(
    status: str | None = Query(None),
    valid: bool | None = Query(None),
    company: str | None = Query(None),
    limit: int = Query(100, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    query = db.query(Contact, Company.name).outerjoin(Company, Contact.company_id == Company.id)
    if status:
        query = query.filter(Contact.status == status)
    if valid is not None:
        query = query.filter(Contact.email_valid == valid)
    if company:
        query = query.filter(Company.name.ilike(f"%{company}%"))
    query = query.order_by(Contact.created_at.desc()).offset(offset).limit(limit)

    return [_to_out(contact, company_name) for contact, company_name in query.all()]


@router.get("/{contact_id}", response_model=ContactOut)
def get_contact(contact_id: int, db: Session = Depends(get_db)):
    contact = db.get(Contact, contact_id)
    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")
    company = db.get(Company, contact.company_id) if contact.company_id else None
    return _to_out(contact, company.name if company else None)


@router.post("/discover")
def discover_emails(domain: str, company_name: str | None = None, db: Session = Depends(get_db)):
    """Optional Phase 7: find and store HR emails from a company's website."""
    emails = career_pages.find_emails_for_domain(domain)
    if not emails:
        return {"found": 0, "stored": 0, "emails": []}

    normalized = (company_name or domain).lower()
    company = db.query(Company).filter(Company.normalized_name == normalized).first()
    if not company:
        company = Company(name=company_name or domain, normalized_name=normalized, domain=domain)
        db.add(company)
        db.flush()

    stored = 0
    for email in emails:
        if db.query(Contact).filter(Contact.email == email).first():
            continue
        is_valid, mx_ok, _ = resolver.validate_email_address(email)
        db.add(
            Contact(
                company_id=company.id,
                email=email,
                source="career_page",
                email_valid=is_valid,
                mx_ok=mx_ok,
            )
        )
        stored += 1
    db.commit()
    return {"found": len(emails), "stored": stored, "emails": emails}


@router.post("/validate")
def validate_contacts(
    unvalidated_only: bool = Query(False),
    limit: int = Query(500, le=5000),
    db: Session = Depends(get_db),
):
    """Validate email addresses (syntax + MX) and mark is_role_address."""
    query = db.query(Contact)
    if unvalidated_only:
        query = query.filter((Contact.validated_at.is_(None)) | (Contact.email_valid.is_(None)))
    contacts = query.order_by(Contact.id.asc()).limit(limit).all()

    suppressed = {
        row.email.lower()
        for row in db.query(Suppression.email).all()
    }

    validated = 0
    invalid = 0
    for contact in contacts:
        is_valid, mx_ok, _error = resolver.validate_email_address(contact.email)
        # A hard bounce or unsubscribe means this mailbox is gone, regardless of
        # what syntax/MX say. Keep it flagged invalid so the queue never retries it.
        if contact.email.lower() in suppressed:
            is_valid = False
            mx_ok = False
        contact.email_valid = is_valid
        contact.mx_ok = mx_ok
        contact.is_role_address = contact.email.split("@")[0].lower() in {
            "admin", "support", "info", "sales", "contact", "help", "billing",
            "hr", "careers", "jobs", "recruitment", "noreply", "no-reply",
            "webmaster", "postmaster", "hostmaster",
        }
        contact.validated_at = now_local(config_yaml)
        validated += 1 if is_valid else 0
        invalid += 0 if is_valid else 1
    db.commit()
    return {"validated": validated, "invalid": invalid, "total": len(contacts)}

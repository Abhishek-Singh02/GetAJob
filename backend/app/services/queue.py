"""Build the day's email queue with caps, dedupe and account locking."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.config import config_yaml
from backend.app.models import (
    Account,
    Company,
    Contact,
    ContactStatus,
    Document,
    Email,
    EmailStatus,
    Job,
    JobStatus,
    Suppression,
    Template,
)
from backend.app.services import templates as tpl
from backend.app.services.default_templates import (
    APPLICATION_BODY,
    APPLICATION_SUBJECT,
    OUTREACH_BODY,
    OUTREACH_SUBJECT,
)
from backend.app.services.timeutil import now_local, ramp_cap

DEFAULT_APPLICATION_SUBJECT = APPLICATION_SUBJECT
DEFAULT_APPLICATION_BODY = APPLICATION_BODY
DEFAULT_OUTREACH_SUBJECT = OUTREACH_SUBJECT
DEFAULT_OUTREACH_BODY = OUTREACH_BODY


@dataclass
class BuildResult:
    created: list[dict] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=dict)

    def skip(self, reason: str) -> None:
        self.skipped[reason] = self.skipped.get(reason, 0) + 1


def _sent_today(db: Session, account_label: str, config: dict) -> int:
    start = now_local(config).replace(hour=0, minute=0, second=0, microsecond=0)
    return (
        db.query(func.count(Email.id))
        .filter(
            Email.account_label == account_label,
            Email.status == EmailStatus.SENT,
            Email.sent_at >= start.replace(tzinfo=None),
        )
        .scalar()
        or 0
    )


def remaining_cap(db: Session, account: Account, config: dict) -> int:
    cap = ramp_cap(account, config)
    return max(0, cap - _sent_today(db, account.label, config))


def _suppressed(db: Session, email: str) -> bool:
    return db.query(Suppression.id).filter(Suppression.email == email.lower()).first() is not None


def _allowed_recipients(config: dict) -> set[str]:
    """When an allowlist is configured, only those recipients may be queued."""
    raw = ((config.get("queue") or {}).get("allowed_contact_emails") or [])
    return {str(e).strip().lower() for e in raw if str(e).strip()}


def _recipient_allowed(email: str, config: dict) -> bool:
    allowed = _allowed_recipients(config)
    if not allowed:
        return True
    return (email or "").strip().lower() in allowed


def _contact_has_email(db: Session, contact_id: int) -> bool:
    return db.query(Email.id).filter(Email.contact_id == contact_id).first() is not None


def _company_email_today(db: Session, company_id: int, config: dict) -> bool:
    start = now_local(config).replace(hour=0, minute=0, second=0, microsecond=0)
    from sqlalchemy import or_

    count = (
        db.query(func.count(Email.id))
        .join(Contact, Email.contact_id == Contact.id)
        .filter(
            Contact.company_id == company_id,
            or_(Email.status == EmailStatus.QUEUED, Email.status == EmailStatus.SENT),
            Email.created_at >= start.replace(tzinfo=None),
        )
        .scalar()
        or 0
    )
    return count > 0


def _company_emails_today(db: Session, company_id: int, config: dict) -> int:
    start = now_local(config).replace(hour=0, minute=0, second=0, microsecond=0)
    return (
        db.query(func.count(Email.id))
        .join(Contact, Email.contact_id == Contact.id)
        .filter(
            Contact.company_id == company_id,
            Email.created_at >= start.replace(tzinfo=None),
        )
        .scalar()
        or 0
    )


def _campaign_config(config: dict) -> dict:
    campaign = (config.get("queue") or {}).get("sheet_campaign") or {}
    return {
        "enabled": bool(campaign.get("enabled", False)),
        "companies_per_day": int(campaign.get("companies_per_day", 0) or 0),
        "contacts_per_company_per_day": int(
            campaign.get("contacts_per_company_per_day", 1) or 1
        ),
        "company_order": campaign.get("company_order", "least_contacted_first"),
    }


def _sheet_companies(db: Session, config: dict) -> list[int]:
    """
    Sheet companies ordered for a day-by-day campaign: companies never contacted
    come first, then the ones contacted longest ago.
    """
    rows = (
        db.query(
            Contact.company_id,
            func.max(Email.created_at),
        )
        .outerjoin(Email, Email.contact_id == Contact.id)
        .filter(Contact.source == "sheet")
        .group_by(Contact.company_id)
        .all()
    )
    never = [cid for cid, last_at in rows if last_at is None]
    touched = sorted(
        (last_at, cid) for cid, last_at in rows if last_at is not None
    )
    return never + [cid for _last, cid in touched]


def _company_contact_count(db: Session, company_id: int) -> int:
    return (
        db.query(func.count(func.distinct(Email.contact_id)))
        .join(Contact, Email.contact_id == Contact.id)
        .filter(Contact.company_id == company_id)
        .scalar()
        or 0
    )


def _pick_template(db: Session, kind: str, role_family: str | None):
    query = db.query(Template).filter(Template.kind == kind, Template.active.is_(True))
    if role_family:
        exact = query.filter(Template.role_family == role_family).first()
        if exact:
            return exact
    return query.filter(Template.role_family.is_(None)).first() or query.first()


def _doc(db: Session, label: str):
    return db.query(Document).filter(Document.label == label).first()


def _render(role_family, contact, job, template, kind):
    context = tpl.build_context(
        contact_name=contact.name,
        company=(job.company_name if job else None) or _company_name(contact),
        job_title=job.title if job else None,
        job_url=job.job_url if job else None,
        matched_keywords=(job.matched_keywords if job else None),
    )
    if template:
        subject = tpl.render(template.subject, context)
        body = tpl.render(template.body_text, context)
        template_id = template.id
    else:
        if kind == "application":
            subject = tpl.render(DEFAULT_APPLICATION_SUBJECT, context)
            body = tpl.render(DEFAULT_APPLICATION_BODY, context)
        else:
            subject = tpl.render(DEFAULT_OUTREACH_SUBJECT, context)
            body = tpl.render(DEFAULT_OUTREACH_BODY, context)
        template_id = None
    return subject, body, template_id


_COMPANY_NAMES: dict[int, str] = {}


def _company_name(contact):
    return _COMPANY_NAMES.get(getattr(contact, "company_id", None)) or "your company"


def _queue_application(db, account, contact, job, config, result: BuildResult) -> bool:
    company_id = contact.company_id
    if _company_email_today(db, company_id, config):
        result.skip("company_already_emailed_today")
        return False
    max_total = (config.get("queue") or {}).get("max_contacts_per_company", 2)
    if _company_contact_count(db, company_id) >= max_total:
        result.skip("company_contact_limit")
        return False

    role_family = job.role_family
    template = _pick_template(db, "application", role_family)
    subject, body, template_id = _render(role_family, contact, job, template, "application")

    choice = (job.resume_choice or "A").upper()
    resume = _doc(db, f"resume_{choice.lower()}")
    cover = _doc(db, f"cover_{choice.lower()}")

    email = Email(
        contact_id=contact.id,
        job_id=job.id,
        account_label=account.label,
        template_id=template_id,
        resume_doc_id=resume.id if resume else None,
        cover_doc_id=cover.id if cover else None,
        subject=subject,
        body=body,
        status=EmailStatus.QUEUED,
        scheduled_for=now_local(config).replace(tzinfo=None),
        kind="application",
    )
    db.add(email)
    db.flush()
    contact.assigned_account = contact.assigned_account or account.label
    contact.status = ContactStatus.QUEUED
    result.created.append(_preview(email, contact, job))
    return True


def _queue_outreach(db, account, contact, config, result: BuildResult) -> bool:
    company_id = contact.company_id
    campaign = _campaign_config(config)
    per_company_per_day = campaign.get("contacts_per_company_per_day") or 1
    if campaign.get("enabled"):
        if _company_emails_today(db, company_id, config) >= per_company_per_day:
            result.skip("company_already_emailed_today")
            return False
    elif _company_email_today(db, company_id, config):
        result.skip("company_already_emailed_today")
        return False
    max_total = (config.get("queue") or {}).get("max_contacts_per_company", 2)
    if _company_contact_count(db, company_id) >= max_total:
        result.skip("company_contact_limit")
        return False

    template = _pick_template(db, "outreach", None)
    subject, body, template_id = _render(None, contact, None, template, "outreach")

    resume = _doc(db, "resume_a")
    cover = _doc(db, "cover_a")

    email = Email(
        contact_id=contact.id,
        job_id=None,
        account_label=account.label,
        template_id=template_id,
        resume_doc_id=resume.id if resume else None,
        cover_doc_id=cover.id if cover else None,
        subject=subject,
        body=body,
        status=EmailStatus.QUEUED,
        scheduled_for=now_local(config).replace(tzinfo=None),
        kind="outreach",
    )
    db.add(email)
    db.flush()
    contact.assigned_account = contact.assigned_account or account.label
    contact.status = ContactStatus.QUEUED
    result.created.append(_preview(email, contact, None))
    return True


def _preview(email: Email, contact: Contact, job: Job | None) -> dict:
    return {
        "email_id": email.id,
        "account": email.account_label,
        "contact_id": contact.id,
        "contact_email": contact.email,
        "contact_name": contact.name,
        "company": _COMPANY_NAMES.get(contact.company_id),
        "job_id": job.id if job else None,
        "job_title": job.title if job else None,
        "kind": email.kind,
        "subject": email.subject,
        "body": email.body,
    }


def build_queue(db: Session, config: dict | None = None) -> BuildResult:
    config = config or config_yaml
    result = BuildResult()

    global _COMPANY_NAMES
    _COMPANY_NAMES = {c.id: c.name for c in db.query(Company).all()}

    accounts = {a.label: a for a in db.query(Account).all()}
    account_a = accounts.get("A")
    account_b = accounts.get("B")

    # --- Account A: shortlisted jobs with a contact, highest score first ---
    if account_a and not account_a.paused:
        remaining = remaining_cap(db, account_a, config)
        if remaining > 0:
            jobs = (
                db.query(Job)
                .filter(Job.status == JobStatus.SHORTLISTED, Job.company_id.isnot(None))
                .order_by(Job.score.desc().nullslast())
                .all()
            )
            for job in jobs:
                if remaining <= 0:
                    break
                contacts = (
                    db.query(Contact)
                    .filter(
                        Contact.company_id == job.company_id,
                        Contact.email_valid.is_(True),
                        Contact.status == ContactStatus.NEW,
                    )
                    .all()
                )
                for contact in contacts:
                    if _suppressed(db, contact.email):
                        result.skip("suppressed")
                        continue
                    if not _recipient_allowed(contact.email, config):
                        result.skip("not_allowed")
                        continue
                    if _contact_has_email(db, contact.id):
                        result.skip("already_emailed")
                        continue
                    if contact.assigned_account and contact.assigned_account != "A":
                        result.skip("locked_to_other_account")
                        continue
                    if _queue_application(db, account_a, contact, job, config, result):
                        remaining -= 1
                        break  # one application per job

    # --- Account B: unsent sheet contacts, preferred companies first ---
    if account_b and not account_b.paused:
        remaining = remaining_cap(db, account_b, config)
        if remaining > 0:
            campaign = _campaign_config(config)
            preferred = {
                cid
                for (cid,) in db.query(Job.company_id)
                .filter(Job.status == JobStatus.SHORTLISTED, Job.company_id.isnot(None))
                .distinct()
                .all()
            }
            contacts = (
                db.query(Contact)
                .filter(
                    Contact.email_valid.is_(True),
                    Contact.status == ContactStatus.NEW,
                    Contact.source == "sheet",
                )
                .all()
            )
            contacts.sort(key=lambda c: (c.company_id not in preferred, c.id))

            if campaign.get("enabled"):
                per_day = campaign.get("companies_per_day") or 0
                order = _sheet_companies(db, config)
                allowed_companies = set(order)
                if per_day > 0:
                    companies_with_contact_today = {
                        cid
                        for (cid,) in db.query(Contact.company_id)
                        .join(Email, Email.contact_id == Contact.id)
                        .filter(
                            Email.created_at
                            >= now_local(config)
                            .replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
                        )
                        .distinct()
                        .all()
                    }
                    fresh = [cid for cid in order if cid not in companies_with_contact_today]
                    allowed_companies = set(fresh[:per_day])
                contacts = [c for c in contacts if c.company_id in allowed_companies]

            for contact in contacts:
                if remaining <= 0:
                    break
                if _suppressed(db, contact.email):
                    result.skip("suppressed")
                    continue
                if not _recipient_allowed(contact.email, config):
                    result.skip("not_allowed")
                    continue
                if _contact_has_email(db, contact.id):
                    result.skip("already_emailed")
                    continue
                if contact.assigned_account and contact.assigned_account != "B":
                    result.skip("locked_to_other_account")
                    continue
                if _queue_outreach(db, account_b, contact, config, result):
                    remaining -= 1

    db.commit()
    return result

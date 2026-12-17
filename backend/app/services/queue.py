"""Build the day's email queue with caps, dedupe and account locking."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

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
from backend.app.services.company_match import link_jobs_to_companies
from backend.app.services.importer import (
    backfill_job_emails,
    create_contacts_from_job_emails,
)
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

_OUTREACH_COUNTER = 0


def _next_scheduled(config: dict) -> datetime:
    """Return the next send slot, staggered by the configured delay so sends
    are paced instead of all firing at once."""
    global _OUTREACH_COUNTER
    delay = (config.get("sending") or {}).get("delay_seconds", [120, 300])
    delay_hi = max(int(delay[1] if isinstance(delay, (list, tuple)) else delay), 60)
    base = now_local(config).replace(tzinfo=None)
    _OUTREACH_COUNTER += 1
    return base + timedelta(seconds=delay_hi * _OUTREACH_COUNTER)

OUTREACH_CONTACT_STATUSES = (
    ContactStatus.NEW,
    ContactStatus.QUEUED,
    ContactStatus.SENT,
)


def _day_key(config: dict) -> str:
    return now_local(config).strftime("%Y-%m-%d")


def _day_start(config: dict) -> datetime:
    return now_local(config).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)


@dataclass
class AccountStats:
    label: str
    paused: bool = False
    cap: int = 0
    remaining: int = 0
    queued: int = 0
    considered: int = 0
    companies: int = 0
    jobs: int = 0
    reasons: dict[str, int] = field(default_factory=dict)

    def skip(self, reason: str) -> None:
        self.reasons[reason] = self.reasons.get(reason, 0) + 1

    def as_dict(self) -> dict:
        return {
            "account": self.label,
            "paused": self.paused,
            "daily_cap": self.cap,
            "remaining_cap": self.remaining,
            "queued": self.queued,
            "considered": self.considered,
            "companies": self.companies,
            "jobs": self.jobs,
            "reasons": self.reasons,
        }


@dataclass
class BuildResult:
    created: list[dict] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=dict)
    summary: dict = field(default_factory=dict)
    next_send_at: datetime | None = None

    def skip(self, reason: str) -> None:
        self.skipped[reason] = self.skipped.get(reason, 0) + 1


def _sent_today(db: Session, account_label: str, config: dict) -> int:
    start = _day_start(config)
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


def _contact_emailed_today(db: Session, contact_id: int, config: dict) -> bool:
    start = _day_start(config)
    return (
        db.query(Email.id)
        .filter(Email.contact_id == contact_id, Email.created_at >= start.replace(tzinfo=None))
        .first()
        is not None
    )


def _contact_has_application(db: Session, contact_id: int, job_id: int | None = None) -> bool:
    query = db.query(Email.id).filter(
        Email.contact_id == contact_id,
        Email.kind == "application",
    )
    if job_id is not None:
        query = query.filter(Email.job_id == job_id)
    return query.first() is not None


def _company_email_today(db: Session, company_id: int, config: dict) -> bool:
    start = _day_start(config)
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
    start = _day_start(config)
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


def _companies_emailed_today(db: Session, config: dict) -> set[int]:
    start = _day_start(config)
    rows = (
        db.query(Contact.company_id)
        .join(Email, Email.contact_id == Contact.id)
        .filter(Email.created_at >= start.replace(tzinfo=None))
        .distinct()
        .all()
    )
    return {cid for (cid,) in rows}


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


def _sheet_companies(db: Session, config: dict, order: str = "least_contacted_first") -> list[int]:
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
    if order == "most_contacted_first":
        return [cid for _last, cid in reversed(touched)] + never
    if order == "sheet_order":
        return sorted(cid for cid, _last in rows)
    return never + [cid for _last, cid in touched]


def _company_contact_count(db: Session, company_id: int) -> int:
    return (
        db.query(func.count(func.distinct(Email.contact_id)))
        .join(Contact, Email.contact_id == Contact.id)
        .filter(Contact.company_id == company_id)
        .scalar()
        or 0
    )


def _last_contacted_at(db: Session, contact_ids: list[int]) -> dict[int, datetime]:
    out: dict[int, datetime] = {}
    for i in range(0, len(contact_ids), 400):
        chunk = contact_ids[i : i + 400]
        rows = (
            db.query(Email.contact_id, func.max(Email.created_at))
            .filter(Email.contact_id.in_(chunk))
            .group_by(Email.contact_id)
            .all()
        )
        for contact_id, last_at in rows:
            out[contact_id] = last_at
    return out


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
        scheduled_for=_next_scheduled(config),
        kind="application",
        day_key=_day_key(config),
    )
    db.add(email)
    db.flush()
    contact.assigned_account = contact.assigned_account or account.label
    contact.status = ContactStatus.QUEUED
    result.created.append(_preview(email, contact, None))
    return True


def _queue_outreach(
    db,
    account,
    contact,
    config,
    result: BuildResult,
    known_contact: bool,
) -> bool:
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
    if not known_contact and _company_contact_count(db, company_id) >= max_total:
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
        scheduled_for=_next_scheduled(config),
        kind="outreach",
        day_key=_day_key(config),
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
        "scheduled_for": email.scheduled_for.isoformat() if email.scheduled_for else None,
    }


def _build_account_a(db: Session, account: Account, config: dict, result: BuildResult) -> AccountStats:
    stats = AccountStats(label=account.label, paused=bool(account.paused))
    if account.paused:
        return stats
    cap = ramp_cap(account, config)
    remaining = max(0, cap - _sent_today(db, account.label, config))
    stats.cap = cap
    stats.remaining = remaining
    if remaining <= 0:
        stats.skip("daily_cap_reached")
        return stats

    jobs = (
        db.query(Job)
        .filter(Job.status == JobStatus.SHORTLISTED)
        .order_by(Job.score.desc().nullslast())
        .all()
    )
    stats.jobs = len(jobs)
    linked_jobs = [job for job in jobs if job.company_id is not None]
    stats.companies = len({job.company_id for job in linked_jobs})
    if len(jobs) > len(linked_jobs):
        stats.skip("job_without_company")

    for job in linked_jobs:
        if remaining <= 0:
            break

        # Priority 1: job_post contacts from this specific job's emails_found
        job_post_contacts = []
        if job.emails_found:
            for email in job.emails_found:
                email = email.strip().lower()
                if not email:
                    continue
                contact = (
                    db.query(Contact)
                    .filter(
                        Contact.email == email,
                        Contact.source == "job_post",
                        Contact.email_valid.is_(True),
                    )
                    .first()
                )
                if contact and contact.company_id == job.company_id:
                    job_post_contacts.append(contact)

        # Priority 2: sheet contacts for this company
        sheet_contacts = (
            db.query(Contact)
            .filter(
                Contact.company_id == job.company_id,
                Contact.email_valid.is_(True),
                Contact.source == "sheet",
                Contact.status == ContactStatus.NEW,
            )
            .all()
        )

        contacts = job_post_contacts + sheet_contacts
        if not contacts:
            stats.skip("no_contact")
            continue

        for contact in contacts:
            if remaining <= 0:
                break
            if _suppressed(db, contact.email):
                result.skip("suppressed")
                stats.skip("suppressed")
                continue
            if not _recipient_allowed(contact.email, config):
                result.skip("not_allowed")
                stats.skip("not_allowed")
                continue
            if _contact_emailed_today(db, contact.id, config):
                result.skip("already_emailed_today")
                stats.skip("already_emailed_today")
                continue
            if _contact_has_application(db, contact.id, job.id):
                result.skip("already_emailed")
                stats.skip("already_emailed")
                continue
            if contact.assigned_account and contact.assigned_account != "A":
                result.skip("locked_to_other_account")
                stats.skip("locked_to_other_account")
                continue
            if _queue_application(db, account, contact, job, config, result):
                remaining -= 1
                stats.remaining = remaining
                stats.queued += 1
                break

    return stats


def _build_account_b(db: Session, account: Account, config: dict, result: BuildResult) -> AccountStats:
    """
    Daily "ask for a job" outreach over the imported company list.

    Every sheet company is a target whether or not it has a scraped job: the
    rotation starts with the companies contacted longest ago, so each day a
    different slice of the list is asked.
    """
    stats = AccountStats(label=account.label, paused=bool(account.paused))
    if account.paused:
        return stats
    cap = ramp_cap(account, config)
    remaining = max(0, cap - _sent_today(db, account.label, config))
    stats.cap = cap
    stats.remaining = remaining
    if remaining <= 0:
        stats.skip("daily_cap_reached")
        return stats

    campaign = _campaign_config(config)
    contacts = (
        db.query(Contact)
        .filter(
            Contact.email_valid.is_(True),
            Contact.source == "sheet",
            Contact.status.in_(OUTREACH_CONTACT_STATUSES),
        )
        .all()
    )
    stats.considered = len(contacts)
    if not contacts:
        stats.skip("no_contact")
        return stats

    by_company: dict[int, list[Contact]] = defaultdict(list)
    for contact in contacts:
        by_company[contact.company_id].append(contact)

    order = _sheet_companies(db, config, campaign.get("company_order", "least_contacted_first"))
    company_ids = [cid for cid in order if cid in by_company]
    known = set(company_ids)
    company_ids.extend(cid for cid in by_company if cid not in known)

    if campaign.get("enabled"):
        per_day = campaign.get("companies_per_day") or 0
        if per_day > 0:
            today = _companies_emailed_today(db, config)
            fresh = [cid for cid in company_ids if cid not in today]
            company_ids = fresh[:per_day]

    last_contacted = _last_contacted_at(db, [contact.id for contact in contacts])
    today = _day_start(config).date()

    for company_id in company_ids:
        if remaining <= 0:
            break
        stats.companies += 1
        group = sorted(
            by_company[company_id],
            key=lambda c: (
                last_contacted.get(c.id) is not None,
                last_contacted.get(c.id) or datetime.max,
                c.id,
            ),
        )
        for contact in group:
            if remaining <= 0:
                break
            last_at = last_contacted.get(contact.id)
            known_contact = last_at is not None
            if known_contact and last_at.date() >= today:
                result.skip("already_emailed_today")
                stats.skip("already_emailed_today")
                continue
            if _suppressed(db, contact.email):
                result.skip("suppressed")
                stats.skip("suppressed")
                continue
            if not _recipient_allowed(contact.email, config):
                result.skip("not_allowed")
                stats.skip("not_allowed")
                continue
            if contact.assigned_account and contact.assigned_account != "B":
                result.skip("locked_to_other_account")
                stats.skip("locked_to_other_account")
                continue
            if _queue_outreach(db, account, contact, config, result, known_contact):
                remaining -= 1
                stats.remaining = remaining
                stats.queued += 1
                break

    return stats


def _reset_queued_contacts(db: Session, config: dict) -> int:
    """
    Clear stale QUEUED emails from a previous unfinished build and reset their
    contacts back to NEW so they can be considered again today. Contacts with a
    SENT email today keep their state (nothing to redo).
    """
    start = _day_start(config)
    today_start = start.replace(tzinfo=None)

    queued_contact_ids = [
        cid
        for (cid,) in db.query(Email.contact_id)
        .filter(
            Email.status == EmailStatus.QUEUED,
            Email.created_at >= today_start,
        )
        .distinct()
        .all()
    ]

    reset_ids = []
    for contact_id in queued_contact_ids:
        sent_today = (
            db.query(Email.id)
            .filter(
                Email.contact_id == contact_id,
                Email.status == EmailStatus.SENT,
                Email.created_at >= today_start,
            )
            .first()
        )
        if sent_today is None:
            reset_ids.append(contact_id)

    count = len(reset_ids)
    if count:
        db.query(Email).filter(
            Email.contact_id.in_(reset_ids),
            Email.status == EmailStatus.QUEUED,
            Email.created_at >= today_start,
        ).delete(synchronize_session=False)
        db.query(Contact).filter(Contact.id.in_(reset_ids)).update(
            {Contact.status: ContactStatus.NEW, Contact.assigned_account: None},
            synchronize_session=False,
        )
        db.flush()
    return count


def _notes(
    config: dict,
    account_stats: list[AccountStats],
    shortlisted_jobs: int,
    linked_jobs: int,
    linked_now: int,
) -> list[str]:
    notes: list[str] = []
    allowed = _allowed_recipients(config)
    if allowed:
        notes.append(
            "Recipient allowlist is active: only "
            f"{len(allowed)} address(es) in config.yaml -> queue.allowed_contact_emails "
            "may be queued."
        )
    if linked_now:
        notes.append(f"Linked {linked_now} scraped job(s) to imported companies.")
    if shortlisted_jobs and linked_jobs < shortlisted_jobs:
        notes.append(
            f"{shortlisted_jobs - linked_jobs} shortlisted job(s) are not linked to an "
            "imported company yet, so no application can be built for them."
        )
    for stats in account_stats:
        if stats.paused:
            notes.append(f"Account {stats.label} is paused.")
            continue
        if stats.cap <= 0:
            notes.append(
                f"Account {stats.label} has no daily cap configured, so nothing was queued."
            )
            continue
        if stats.remaining <= 0:
            notes.append(
                f"Account {stats.label} already used its daily cap of {stats.cap}."
            )
        if stats.queued == 0:
            if stats.label == "A":
                notes.append(
                    "Account A queued no application: no shortlisted job has an imported "
                    "company with a usable contact."
                )
            else:
                notes.append(
                    "Account B queued no outreach: every contact in the company list was "
                    "blocked, already contacted today, or capped."
                )
    return notes


def build_queue(db: Session, config: dict | None = None) -> BuildResult:
    config = config or config_yaml
    result = BuildResult()

    global _COMPANY_NAMES
    _COMPANY_NAMES = {c.id: c.name for c in db.query(Company).all()}

    # Reset contacts left QUEUED from a previous build that never sent, so they
    # can be considered again today. Contacts with a SENT email today stay as-is.
    _reset_queued_contacts(db, config)

    linking = link_jobs_to_companies(db)
    backfilled = backfill_job_emails(db)
    job_post_contacts = create_contacts_from_job_emails(db)

    accounts = {a.label: a for a in db.query(Account).all()}
    account_a = accounts.get("A")
    account_b = accounts.get("B")

    shortlisted_jobs = db.query(Job.id).filter(Job.status == JobStatus.SHORTLISTED).count()
    linked_jobs = (
        db.query(Job.id)
        .filter(Job.status == JobStatus.SHORTLISTED, Job.company_id.isnot(None))
        .count()
    )

    account_stats: list[AccountStats] = []
    if account_a:
        account_stats.append(_build_account_a(db, account_a, config, result))
    if account_b:
        account_stats.append(_build_account_b(db, account_b, config, result))

    db.commit()

    # Earliest queued send slot -> "time remaining until next send".
    next_send = (
        db.query(func.min(Email.scheduled_for))
        .filter(Email.status == EmailStatus.QUEUED, Email.day_key == _day_key(config))
        .scalar()
    )
    result.next_send_at = next_send

    allowed = _allowed_recipients(config)
    result.summary = {
        "date": _day_key(config),
        "allowlist_enabled": bool(allowed),
        "allowlist_size": len(allowed),
        "shortlisted_jobs": shortlisted_jobs,
        "linked_shortlisted_jobs": linked_jobs,
        "linked_jobs": linking.get("linked", 0),
        "backfilled_job_emails": backfilled.get("updated", 0),
        "job_post_contacts_created": job_post_contacts.get("created", 0),
        "accounts": {stats.label: stats.as_dict() for stats in account_stats},
        "notes": _notes(
            config,
            account_stats,
            shortlisted_jobs,
            linked_jobs,
            linking.get("linked", 0),
        ),
        "next_send_at": result.next_send_at.isoformat() if result.next_send_at else None,
    }
    return result

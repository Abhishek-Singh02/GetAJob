"""Aggregated dashboard overview: funnel, trend, campaign state and next actions."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from backend.app.config import config_yaml, settings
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
)
from backend.app.services.timeutil import now_local, ramp_cap, within_window

TREND_DAYS = 14


def _day_start(config: dict) -> datetime:
    return now_local(config).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)


def _status_value(value) -> str:
    return value.value if hasattr(value, "value") else str(value)


def _count(db: Session, model, *conditions) -> int:
    query = db.query(func.count(model.id))
    for condition in conditions:
        query = query.filter(condition)
    return query.scalar() or 0


def _sent_today(db: Session, account_label: str, config: dict) -> int:
    start = _day_start(config)
    return (
        db.query(func.count(Email.id))
        .filter(
            Email.account_label == account_label,
            Email.status == EmailStatus.SENT,
            Email.sent_at >= start,
        )
        .scalar()
        or 0
    )


def _job_funnel(db: Session) -> list[dict]:
    rows = db.query(Job.status, func.count(Job.id)).group_by(Job.status).all()
    by_status = {_status_value(status): count for status, count in rows}
    total = sum(by_status.values())
    shortlisted = by_status.get(JobStatus.SHORTLISTED.value, 0)
    applied = by_status.get(JobStatus.APPLIED.value, 0)
    ignored = by_status.get(JobStatus.IGNORED.value, 0)
    scored = by_status.get(JobStatus.SCORED.value, 0) + shortlisted + applied
    return [
        {"stage": "Scraped", "value": total},
        {"stage": "Scored", "value": scored},
        {"stage": "Shortlisted", "value": shortlisted},
        {"stage": "Applied", "value": applied},
        {"stage": "Ignored", "value": ignored},
    ]


def _contact_funnel(db: Session) -> list[dict]:
    total = _count(db, Contact)
    valid = _count(db, Contact, Contact.email_valid.is_(True))
    touched = (
        db.query(func.count(func.distinct(Contact.company_id)))
        .join(Email, Email.contact_id == Contact.id)
        .scalar()
        or 0
    )
    sent = _count(db, Email, Email.status == EmailStatus.SENT)
    replied = _count(db, Email, Email.status == EmailStatus.REPLIED)
    bounced = _count(db, Email, Email.status == EmailStatus.BOUNCED)
    return [
        {"stage": "Imported", "value": total},
        {"stage": "Valid", "value": valid},
        {"stage": "Companies touched", "value": touched},
        {"stage": "Sent", "value": sent},
        {"stage": "Replied", "value": replied},
        {"stage": "Bounced", "value": bounced},
    ]


def _trend(db: Session, config: dict, days: int = TREND_DAYS) -> list[dict]:
    """Per-day sent/queued/replied/bounced counts for the last N days."""
    today = now_local(config).date()
    start = datetime.combine(today - timedelta(days=days - 1), datetime.min.time())
    rows = (
        db.query(
            func.date(Email.created_at).label("day"),
            func.sum(case((Email.status == EmailStatus.SENT, 1), else_=0)),
            func.sum(case((Email.status == EmailStatus.QUEUED, 1), else_=0)),
            func.sum(case((Email.status == EmailStatus.REPLIED, 1), else_=0)),
            func.sum(case((Email.status == EmailStatus.BOUNCED, 1), else_=0)),
        )
        .filter(Email.created_at >= start)
        .group_by("day")
        .all()
    )
    by_day = {
        str(day): {"sent": sent or 0, "queued": queued or 0, "replied": replied or 0, "bounced": bounced or 0}
        for day, sent, queued, replied, bounced in rows
    }
    out = []
    for offset in range(days):
        day = (today - timedelta(days=days - 1 - offset)).isoformat()
        entry = by_day.get(day, {})
        out.append(
            {
                "date": day,
                "sent": entry.get("sent", 0),
                "queued": entry.get("queued", 0),
                "replied": entry.get("replied", 0),
                "bounced": entry.get("bounced", 0),
            }
        )
    return out


def _account_rows(db: Session, config: dict) -> list[dict]:
    rows = []
    for account in db.query(Account).order_by(Account.label).all():
        cap = ramp_cap(account, config)
        sent_today = _sent_today(db, account.label, config)
        rows.append(
            {
                "label": account.label,
                "role": account.role,
                "address": account.address,
                "paused": bool(account.paused),
                "paused_reason": account.paused_reason,
                "sent_total": account.sent_total or 0,
                "cap_today": cap,
                "sent_today": sent_today,
                "remaining_today": max(0, cap - sent_today),
            }
        )
    return rows


def _campaign_state(config: dict) -> dict:
    queue = config.get("queue") or {}
    campaign = queue.get("sheet_campaign") or {}
    allowlist = [str(e).strip() for e in (queue.get("allowed_contact_emails") or []) if str(e).strip()]
    return {
        "enabled": bool(campaign.get("enabled", False)),
        "companies_per_day": int(campaign.get("companies_per_day", 0) or 0),
        "contacts_per_company_per_day": int(campaign.get("contacts_per_company_per_day", 1) or 1),
        "allowlist_size": len(allowlist),
        "allowlist_restricted": bool(allowlist),
    }


def _action_items(
    db: Session,
    config: dict,
    accounts: list[dict],
    campaign: dict,
    jobs_total: int,
    awaiting_score: int,
    pending_queue: int,
    reply_rate: float | None,
    bounce_rate: float | None,
    shortlisted_without_contact: int,
) -> list[dict]:
    items: list[dict] = []

    for account in accounts:
        if account["paused"]:
            items.append(
                {
                    "id": f"account-paused-{account['label']}",
                    "severity": "critical",
                    "title": f"Account {account['label']} is paused",
                    "detail": account["paused_reason"] or "Paused manually.",
                    "cta": "Resume account",
                    "href": "/accounts",
                }
            )

    if pending_queue > 0:
        items.append(
            {
                "id": "queue-pending",
                "severity": "warning",
                "title": f"{pending_queue} email(s) ready to send",
                "detail": "The queue is built but the run has not finished sending it.",
                "cta": "Open Today",
                "href": "/today",
            }
        )

    if awaiting_score > 0:
        items.append(
            {
                "id": "jobs-awaiting-score",
                "severity": "warning",
                "title": f"{awaiting_score} job(s) waiting to be scored",
                "detail": "Scored jobs become targeted applications for account A.",
                "cta": "Review jobs",
                "href": "/jobs",
            }
        )

    if jobs_total == 0:
        items.append(
            {
                "id": "no-jobs",
                "severity": "warning",
                "title": "No jobs scraped yet",
                "detail": "Run a scrape so account A has roles to apply to.",
                "cta": "Open Scraper",
                "href": "/scraper",
            }
        )

    if shortlisted_without_contact > 0:
        items.append(
            {
                "id": "shortlisted-no-contact",
                "severity": "warning",
                "title": f"{shortlisted_without_contact} shortlisted job(s) have no contact",
                "detail": "Find an HR contact for these companies to unlock the application path.",
                "cta": "View companies",
                "href": "/companies",
            }
        )

    if bounce_rate is not None and bounce_rate > 0.05:
        items.append(
            {
                "id": "high-bounce",
                "severity": "critical",
                "title": f"Bounce rate is {bounce_rate:.0%}",
                "detail": "Above the 5% pause threshold. Invalid contacts are wasting sends.",
                "cta": "Review bounced",
                "href": "/companies",
            }
        )

    if reply_rate is not None and reply_rate > 0:
        items.append(
            {
                "id": "replies",
                "severity": "info",
                "title": f"{reply_rate:.0%} reply rate",
                "detail": "Replies are tracked in the Log page. Follow-ups can be enqueued from there.",
                "cta": "Open Log",
                "href": "/log",
            }
        )

    if not campaign["enabled"]:
        items.append(
            {
                "id": "campaign-off",
                "severity": "info",
                "title": "Sheet campaign is off",
                "detail": "Account B is limited by the daily ramp cap only. Turn on the day-by-day rotation in Settings.",
                "cta": "Open Settings",
                "href": "/settings",
            }
        )

    if campaign["allowlist_restricted"]:
        items.append(
            {
                "id": "allowlist",
                "severity": "info",
                "title": f"Recipient allowlist holds {campaign['allowlist_size']} address(es)",
                "detail": "Only allowlisted contacts can be queued. Widen it deliberately to reach the sheet.",
                "cta": "Open Settings",
                "href": "/settings",
            }
        )

    severity_order = {"critical": 0, "warning": 1, "info": 2}
    items.sort(key=lambda item: severity_order.get(item["severity"], 3))
    return items


def build_overview(db: Session, config: dict | None = None) -> dict:
    config = config or config_yaml
    start = _day_start(config)
    now = now_local(config)

    jobs_total = _count(db, Job)
    jobs_by_status = {
        _status_value(status): count
        for status, count in db.query(Job.status, func.count(Job.id)).group_by(Job.status).all()
    }
    awaiting_score = _count(db, Job, Job.score.is_(None), Job.status.in_([JobStatus.NEW, JobStatus.SCORED]))
    shortlisted = jobs_by_status.get(JobStatus.SHORTLISTED.value, 0)

    companies_total = _count(db, Company)
    companies_touched = (
        db.query(func.count(func.distinct(Contact.company_id)))
        .join(Email, Email.contact_id == Contact.id)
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

    contacts_total = _count(db, Contact)
    contacts_valid = _count(db, Contact, Contact.email_valid.is_(True))
    contacts_new = _count(db, Contact, Contact.status == ContactStatus.NEW)

    emails_total = _count(db, Email)
    emails_sent = _count(db, Email, Email.status == EmailStatus.SENT)
    emails_replied = _count(db, Email, Email.status == EmailStatus.REPLIED)
    emails_bounced = _count(db, Email, Email.status == EmailStatus.BOUNCED)
    emails_failed = _count(db, Email, Email.status == EmailStatus.FAILED)
    emails_queued = _count(db, Email, Email.status == EmailStatus.QUEUED)
    emails_sent_today = (
        db.query(func.count(Email.id))
        .filter(Email.status == EmailStatus.SENT, Email.sent_at >= start)
        .scalar()
        or 0
    )
    emails_today = (
        db.query(func.count(Email.id)).filter(Email.created_at >= start).scalar() or 0
    )
    emails_replied_today = (
        db.query(func.count(Email.id))
        .filter(Email.status == EmailStatus.REPLIED, Email.sent_at >= start)
        .scalar()
        or 0
    )

    delivered = emails_sent
    reply_rate = (emails_replied / delivered) if delivered else None
    bounce_rate = (emails_bounced / delivered) if delivered else None

    shortlisted_company_ids = {
        cid
        for (cid,) in db.query(Job.company_id)
        .filter(Job.status == JobStatus.SHORTLISTED, Job.company_id.isnot(None))
        .distinct()
        .all()
    }
    companies_with_contact = {
        cid
        for (cid,) in db.query(Contact.company_id)
        .filter(Contact.company_id.isnot(None), Contact.email_valid.is_(True))
        .distinct()
        .all()
    }
    shortlisted_without_contact = len(shortlisted_company_ids - companies_with_contact)

    accounts = _account_rows(db, config)
    campaign = _campaign_state(config)

    pending_queue = emails_queued

    profiles_missing = [
        doc.label
        for doc in db.query(Document).all()
        if doc.label.startswith("resume") and not doc.profile_json
    ]

    recent = (
        db.query(Email, Contact.name, Company.name)
        .join(Contact, Email.contact_id == Contact.id)
        .outerjoin(Company, Contact.company_id == Company.id)
        .order_by(Email.id.desc())
        .limit(8)
        .all()
    )

    sending = config.get("sending") or {}

    return {
        "generated_at": now.isoformat(),
        "mode": "dry_run" if settings.DRY_RUN else "live",
        "dry_run": bool(settings.DRY_RUN),
        "send_window": {
            "window": sending.get("window", "10:00-17:30"),
            "days": sending.get("days", []),
            "within_window": within_window(config),
            "timezone": sending.get("timezone", "Asia/Kolkata"),
        },
        "jobs": {
            "total": jobs_total,
            "by_status": jobs_by_status,
            "awaiting_score": awaiting_score,
            "shortlisted": shortlisted,
            "shortlisted_without_contact": shortlisted_without_contact,
            "avg_score": (
                db.query(func.avg(Job.score))
                .filter(Job.status == JobStatus.SHORTLISTED)
                .scalar()
            ),
            "profiles_missing": profiles_missing,
        },
        "contacts": {
            "total": contacts_total,
            "valid": contacts_valid,
            "new": contacts_new,
            "invalid": contacts_total - contacts_valid,
        },
        "companies": {
            "total": companies_total,
            "touched": companies_touched,
            "untouched": max(0, companies_total - companies_touched),
            "today": companies_today,
            "coverage_pct": round(companies_touched / companies_total * 100, 1) if companies_total else 0.0,
        },
        "emails": {
            "total": emails_total,
            "sent": emails_sent,
            "sent_today": emails_sent_today,
            "today": emails_today,
            "replied": emails_replied,
            "replied_today": emails_replied_today,
            "bounced": emails_bounced,
            "failed": emails_failed,
            "queued": emails_queued,
            "reply_rate": round(reply_rate, 4) if reply_rate is not None else None,
            "bounce_rate": round(bounce_rate, 4) if bounce_rate is not None else None,
        },
        "suppressions": _count(db, Suppression),
        "trend": _trend(db, config),
        "funnel": {"jobs": _job_funnel(db), "contacts": _contact_funnel(db)},
        "accounts": accounts,
        "campaign": campaign,
        "action_items": _action_items(
            db,
            config,
            accounts,
            campaign,
            jobs_total,
            awaiting_score,
            pending_queue,
            reply_rate,
            bounce_rate,
            shortlisted_without_contact,
        ),
        "recent_activity": [
            {
                "id": email.id,
                "subject": email.subject,
                "status": _status_value(email.status),
                "kind": email.kind,
                "account_label": email.account_label,
                "contact_name": contact_name,
                "company_name": company_name,
                "sent_at": email.sent_at.isoformat() if email.sent_at else None,
                "error": email.error,
            }
            for email, contact_name, company_name in recent
        ],
    }

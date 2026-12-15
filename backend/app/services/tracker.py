"""IMAP tracker: detect bounces, replies and opt-outs, and enqueue follow-ups.

The core logic operates on plain "message" dicts so it can be tested without a
live inbox. `fetch_messages` adapts imap-tools output into that shape.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from email.utils import parseaddr

from sqlalchemy.orm import Session

from backend.app.config import config_yaml, settings
from backend.app.models import (
    Account,
    Contact,
    ContactStatus,
    Email,
    EmailStatus,
    Job,
    JobStatus,
    Suppression,
)
from backend.app.services.timeutil import now_local

logger = logging.getLogger(__name__)

OPT_OUT_WORDS = {"no", "stop", "unsubscribe", "remove", "not interested", "no thanks", "no thank you"}

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")


def _norm_id(value: str | None) -> str | None:
    if not value:
        return None
    return value.strip().strip("<>").strip() or None


def is_bounce(sender: str, subject: str) -> bool:
    s = (sender or "").lower()
    subj = (subject or "").lower()
    if "mailer-daemon" in s or "postmaster" in s:
        return True
    return "undelivered" in subj or "delivery status" in subj or "delivery failure" in subj


def extract_bounce_recipient(message: dict) -> str | None:
    """Best-effort: X-Failed-Recipients header, else first email in body not our own."""
    failed = message.get("failed_recipients")
    if failed:
        if isinstance(failed, (list, tuple)):
            failed = failed[0] if failed else None
        if failed:
            return str(failed).strip().lower()

    body = message.get("body") or ""
    own = (message.get("own_address") or "").lower()
    for match in _EMAIL_RE.findall(body):
        addr = match.lower()
        if own and addr == own:
            continue
        if "mailer-daemon" in addr or "postmaster" in addr:
            continue
        return addr
    return None


def is_opt_out(body: str) -> bool:
    text = (body or "").strip().lower()
    if not text:
        return False
    # Only treat short replies as opt-outs to avoid false positives on long prose.
    first_line = text.splitlines()[0].strip().strip(".!")
    if first_line in OPT_OUT_WORDS:
        return True
    return any(text == w for w in OPT_OUT_WORDS)


def _find_email_by_references(db: Session, message: dict) -> Email | None:
    refs: list[str] = []
    in_reply_to = _norm_id(message.get("in_reply_to"))
    if in_reply_to:
        refs.append(in_reply_to)
    for r in message.get("references") or []:
        n = _norm_id(r)
        if n:
            refs.append(n)
    if not refs:
        return None
    candidates = db.query(Email).filter(Email.message_id.isnot(None)).all()
    ref_set = set(refs)
    for email in candidates:
        if _norm_id(email.message_id) in ref_set:
            return email
    return None


def _suppress(db: Session, email_addr: str, reason: str) -> None:
    if not email_addr:
        return
    addr = email_addr.lower()
    if db.query(Suppression.id).filter(Suppression.email == addr).first():
        return
    db.add(Suppression(email=addr, reason=reason))


def handle_bounce(db: Session, message: dict) -> str | None:
    recipient = extract_bounce_recipient(message)
    if not recipient:
        return None
    email = (
        db.query(Email)
        .join(Contact, Email.contact_id == Contact.id)
        .filter(Contact.email == recipient)
        .order_by(Email.id.desc())
        .first()
    )
    if email:
        email.status = EmailStatus.BOUNCED
        contact = db.get(Contact, email.contact_id)
        if contact:
            contact.status = ContactStatus.BOUNCED
    contact = db.query(Contact).filter(Contact.email == recipient).first()
    if contact:
        contact.status = ContactStatus.BOUNCED
    _suppress(db, recipient, "bounce")
    return recipient


def handle_reply(db: Session, message: dict) -> dict:
    """Match a reply to a stored email; update statuses and honor opt-outs."""
    matched = _find_email_by_references(db, message)
    body = message.get("body") or ""
    opt_out = is_opt_out(body)

    if matched:
        matched.status = EmailStatus.REPLIED
        contact = db.get(Contact, matched.contact_id)
        if contact:
            contact.status = ContactStatus.REPLIED
            if opt_out:
                _suppress(db, contact.email, "unsubscribe")
        if matched.job_id:
            job = db.get(Job, matched.job_id)
            if job:
                job.status = JobStatus.REPLIED
    elif opt_out:
        sender = message.get("from_") or ""
        addr = parseaddr(sender)[1] or None
        _suppress(db, addr, "unsubscribe")

    return {"matched_email_id": matched.id if matched else None, "opt_out": opt_out}


def poll_messages(db: Session, messages: list[dict]) -> dict:
    """Process a batch of inbox messages. Returns a small summary."""
    summary = {"bounces": 0, "replies": 0, "opt_outs": 0, "unmatched": 0}
    for message in messages:
        if is_bounce(message.get("from_", ""), message.get("subject", "")):
            if handle_bounce(db, message):
                summary["bounces"] += 1
            continue
        result = handle_reply(db, message)
        if result["matched_email_id"]:
            summary["replies"] += 1
        elif result["opt_out"]:
            summary["opt_outs"] += 1
        else:
            summary["unmatched"] += 1
    db.commit()
    return summary


# ---------------------------------------------------------------------------
# Follow-ups
# ---------------------------------------------------------------------------
def enqueue_followups(db: Session, config: dict | None = None) -> int:
    """One follow-up per sent email older than followup_after_days with no reply."""
    config = config or config_yaml
    sending = config.get("sending") or {}
    if not sending.get("followups_enabled", False):
        return 0

    after_days = sending.get("followup_after_days", 6)
    cutoff = now_local(config).replace(tzinfo=None) - timedelta(days=after_days)

    candidates = (
        db.query(Email)
        .filter(
            Email.status == EmailStatus.SENT,
            Email.sent_at.isnot(None),
            Email.sent_at <= cutoff,
        )
        .all()
    )
    created = 0
    for email in candidates:
        existing = (
            db.query(Email)
            .filter(Email.contact_id == email.contact_id, Email.kind == "followup")
            .first()
        )
        if existing:
            continue
        followup = Email(
            contact_id=email.contact_id,
            job_id=email.job_id,
            account_label=email.account_label,
            template_id=email.template_id,
            resume_doc_id=email.resume_doc_id,
            cover_doc_id=email.cover_doc_id,
            subject=f"Re: {email.subject}",
            body=(
                "Hi again,\n\nJust following up on my earlier note in case it got buried. "
                "Happy to share more if there's a fit.\n\n"
                "If this isn't relevant, reply 'no' and I won't write again.\n\n"
                "Best,\nAbhishek"
            ),
            status=EmailStatus.QUEUED,
            scheduled_for=now_local(config).replace(tzinfo=None),
            kind="followup",
            thread_key=email.message_id,
        )
        db.add(followup)
        created += 1
    db.commit()
    return created


# ---------------------------------------------------------------------------
# Live IMAP fetch (imap-tools)
# ---------------------------------------------------------------------------
def fetch_messages(label: str, limit: int = 50) -> list[dict]:
    """Read recent messages from an account's Gmail inbox as abstract dicts."""
    from imap_tools import MailBox, AND  # imported lazily

    if label == "A":
        address, password = settings.GMAIL_A_ADDRESS, settings.GMAIL_A_APP_PASSWORD
    else:
        address, password = settings.GMAIL_B_ADDRESS, settings.GMAIL_B_APP_PASSWORD
    if not address or not password:
        return []

    out: list[dict] = []
    with MailBox("imap.gmail.com").login(address, password) as mailbox:
        for msg in mailbox.fetch(AND(all=True), limit=limit, reverse=True, mark_seen=False):
            body = ""
            if msg.text:
                body = msg.text[:1000]
            elif msg.html:
                body = re.sub(r"<[^>]+>", " ", msg.html)[:1000]
            out.append(
                {
                    "from_": msg.from_,
                    "subject": msg.subject,
                    "message_id": msg.headers.get("message-id", (None,))[0] if msg.headers.get("message-id") else None,
                    "in_reply_to": msg.headers.get("in-reply-to", (None,))[0] if msg.headers.get("in-reply-to") else None,
                    "references": list(msg.headers.get("references", ())),
                    "failed_recipients": list(msg.headers.get("x-failed-recipients", ())),
                    "body": body,
                    "own_address": address,
                }
            )
    return out


def poll_account(db: Session, label: str) -> dict:
    messages = fetch_messages(label)
    if not messages:
        return {"bounces": 0, "replies": 0, "opt_outs": 0, "unmatched": 0}
    return poll_messages(db, messages)

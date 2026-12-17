"""Email sender: atomic claim, SMTP or DRY_RUN .eml, caps/ramp, pause rules."""

from __future__ import annotations

import asyncio
import logging
import random
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path

from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.config import config_yaml, settings
from backend.app.models import (
    Account,
    Contact,
    Document,
    Email,
    EmailStatus,
    Run,
    RunStatus,
)
from backend.app.services.timeutil import now_local, ramp_cap, within_window

logger = logging.getLogger(__name__)

OUTBOX_DIR = Path(__file__).resolve().parents[3] / "data" / "outbox"
REPLY_TO = ""  # populated from config at send time


# ---------------------------------------------------------------------------
# Claiming
# ---------------------------------------------------------------------------
def claim_next_queued(db: Session, account_label: str | None = None, skip_paused: bool = True) -> Email | None:
    """
    Atomically claim the next queued email by flipping status queued -> sending.
    Safe against concurrent claimers and against restart (already 'sending' or
    'sent' rows are never reclaimed, and the UNIQUE(contact_id, kind) blocks dupes).
    When skip_paused is True, emails belonging to a paused account are skipped so
    other accounts can keep sending while the paused account cools down.
    """
    while True:
        q = db.query(Email.id).filter(Email.status == EmailStatus.QUEUED)
        if account_label:
            q = q.filter(Email.account_label == account_label)
        if skip_paused:
            q = q.join(Account, Email.account_label == Account.label).filter(Account.paused.is_(False))  # noqa: E712
        candidate = q.order_by(Email.scheduled_for.asc(), Email.id.asc()).first()
        if not candidate:
            return None

        updated = (
            db.query(Email)
            .filter(Email.id == candidate.id, Email.status == EmailStatus.QUEUED)
            .update({Email.status: EmailStatus.SENDING}, synchronize_session=False)
        )
        db.commit()
        if updated == 1:
            db.expire_all()
            return db.get(Email, candidate.id)
        # Lost the race; try the next candidate.


# ---------------------------------------------------------------------------
# Message construction
# ---------------------------------------------------------------------------
def _read_doc(db: Session, doc_id: int | None) -> tuple[str, bytes] | None:
    if not doc_id:
        return None
    doc = db.get(Document, doc_id)
    if not doc or not doc.path:
        return None
    path = Path(doc.path)
    if not path.exists():
        logger.warning("Attachment missing on disk: %s", doc.path)
        return None
    return path.name, path.read_bytes()


def build_message(db: Session, email: Email, from_addr: str, reply_to: str | None = None) -> EmailMessage:
    contact = db.get(Contact, email.contact_id)
    msg = EmailMessage()
    msg["From"] = from_addr
    msg["To"] = contact.email if contact else ""
    if reply_to:
        msg["Reply-To"] = reply_to
    msg["Subject"] = email.subject
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = email.message_id or make_msgid(domain=from_addr.split("@")[-1] if "@" in from_addr else None)
    msg.set_content(email.body or "")

    for doc_id in (email.resume_doc_id, email.cover_doc_id):
        found = _read_doc(db, doc_id)
        if found:
            name, data = found
            msg.add_attachment(data, maintype="application", subtype="pdf", filename=name)

    return msg


def write_eml(db: Session, email: Email, from_addr: str, reply_to: str | None = None) -> Path:
    OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
    msg = build_message(db, email, from_addr, reply_to)
    # Deterministic filename so a restart that re-runs cannot create a second copy.
    path = OUTBOX_DIR / f"email-{email.id}.eml"
    path.write_bytes(bytes(msg))
    return path


# ---------------------------------------------------------------------------
# SMTP
# ---------------------------------------------------------------------------
async def send_smtp(msg: EmailMessage, address: str, app_password: str) -> None:
    import aiosmtplib

    await aiosmtplib.send(
        msg,
        hostname="smtp.gmail.com",
        port=465,
        use_tls=True,
        username=address,
        password=app_password,
    )


# ---------------------------------------------------------------------------
# Pause rules
# ---------------------------------------------------------------------------
def bounce_rate(db: Session, account_label: str, window: int) -> float:
    recent = (
        db.query(Email)
        .filter(
            Email.account_label == account_label,
            Email.status.in_([EmailStatus.SENT, EmailStatus.BOUNCED]),
        )
        .order_by(Email.id.desc())
        .limit(window)
        .all()
    )
    if not recent:
        return 0.0
    bounced = sum(1 for e in recent if e.status == EmailStatus.BOUNCED)
    return bounced / len(recent)


def evaluate_pause(db: Session, account: Account, config: dict) -> bool:
    sending = config.get("sending") or {}
    threshold = sending.get("bounce_pause_threshold", 0.05)
    window = sending.get("bounce_window", 20)
    rate = bounce_rate(db, account.label, window)
    if rate > threshold:
        account.paused = True
        account.paused_reason = f"bounce rate {rate:.0%} over last {window} sends"
        db.commit()
        logger.warning("Paused account %s: %s", account.label, account.paused_reason)
        return True
    return False


# ---------------------------------------------------------------------------
# Account credentials
# ---------------------------------------------------------------------------
def _account_credentials(label: str) -> tuple[str, str] | None:
    if label == "A":
        return settings.GMAIL_A_ADDRESS, settings.GMAIL_A_APP_PASSWORD
    if label == "B":
        return settings.GMAIL_B_ADDRESS, settings.GMAIL_B_APP_PASSWORD
    return None


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------
async def run_sender(db_factory, run_id: int, config: dict | None = None, stop_event: asyncio.Event | None = None) -> None:
    """
    Process one run: send queued emails with delays, caps, window and pause rules.
    Honors run.status transitions (stop -> stopping) and DRY_RUN.
    """
    config = config or config_yaml
    sending = config.get("sending") or {}
    delay_lo, delay_hi = sending.get("delay_seconds", [120, 300])
    reply_to = sending.get("reply_to") or ""

    async def _sleep_delay(lo: float, hi: float) -> None:
        await asyncio.sleep(random.uniform(lo, hi))

    async def _wait_stop(event: asyncio.Event):
        await event.wait()

    def _finalize(db: Session, status: RunStatus) -> None:
        run = db.get(Run, run_id)
        if run:
            run.status = status
            db.commit()

    while True:
        if stop_event and stop_event.is_set():
            db = db_factory()
            run = db.get(Run, run_id)
            if run:
                run.status = RunStatus.STOPPED
            db.commit()
            db.close()
            break

        db: Session = db_factory()
        try:
            run = db.get(Run, run_id)
            if not run or run.status not in (RunStatus.RUNNING,):
                _finalize(db, RunStatus.STOPPED)
                break

            if not within_window(config):
                logger.info("Outside send window; stopping loop for now.")
                _finalize(db, RunStatus.STOPPED)
                break

            email = claim_next_queued(db, skip_paused=True)
            if not email:
                _finalize(db, RunStatus.COMPLETED)
                break

            account = db.query(Account).filter(Account.label == email.account_label).first()
            if not account or account.paused:
                # Claim already skips paused accounts; this is a safety net.
                email.status = EmailStatus.QUEUED
                db.commit()
                continue

            # Enforce ramp cap today for the account (only counts sends from
            # today so a historical total can't permanently block new sends).
            today_start = now_local(config).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            sent_today = (
                db.query(func.count(Email.id))
                .filter(
                    Email.account_label == account.label,
                    Email.status == EmailStatus.SENT,
                    Email.sent_at >= today_start,
                )
                .scalar()
                or 0
            )
            if sent_today >= ramp_cap(account, config):
                email.status = EmailStatus.QUEUED
                db.commit()
                _finalize(db, RunStatus.STOPPED)
                break

            creds = _account_credentials(account.label)
            from_addr = creds[0] if creds else (account.address or "")
            from_addr = from_addr or "no-reply@localhost"

            try:
                if settings.DRY_RUN:
                    path = write_eml(db, email, from_addr, reply_to)
                    logger.info("[DRY_RUN] wrote %s", path)
                else:
                    if not creds or not creds[1]:
                        raise RuntimeError(f"No credentials for account {account.label}")
                    msg = build_message(db, email, creds[0], reply_to)
                    await send_smtp(msg, creds[0], creds[1])

                email.status = EmailStatus.SENT
                email.sent_at = now_local(config).replace(tzinfo=None)
                email.message_id = email.message_id or make_msgid()
                account.sent_total = (account.sent_total or 0) + 1
                run.sent_count = (run.sent_count or 0) + 1
                db.commit()
            except Exception as e:  # noqa: BLE001
                logger.error("Send failed for email %s: %s", email.id, e)
                email.status = EmailStatus.FAILED
                email.error = str(e)
                run.failed_count = (run.failed_count or 0) + 1
                db.commit()

            evaluate_pause(db, account, config)
        finally:
            db.close()

        if stop_event and stop_event.is_set():
            db = db_factory()
            run = db.get(Run, run_id)
            if run:
                run.status = RunStatus.STOPPED
            db.commit()
            db.close()
            break

        if stop_event:
            # Interruptible delay so stop is responsive instead of waiting the
            # full 120–300s sleep before honoring stop.
            sleep_task = asyncio.create_task(asyncio.sleep(random.uniform(delay_lo, delay_hi)))
            stop_task = asyncio.create_task(_wait_stop(stop_event))
            _, pending = await asyncio.wait(
                [sleep_task, stop_task],
                return_when=asyncio.FIRST_COMPLETED,
            )
            for p in pending:
                p.cancel()
            if stop_task.done() and not stop_task.cancelled():
                db = db_factory()
                run = db.get(Run, run_id)
                if run:
                    run.status = RunStatus.STOPPED
                db.commit()
                db.close()
                break
        else:
            await asyncio.sleep(random.uniform(delay_lo, delay_hi))

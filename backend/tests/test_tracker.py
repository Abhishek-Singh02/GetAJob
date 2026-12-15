import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.models import (
    Base,
    Contact,
    ContactStatus,
    Email,
    EmailStatus,
    Job,
    JobStatus,
    Suppression,
)
from backend.app.services import tracker

engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
Session = sessionmaker(bind=engine)


@pytest.fixture(autouse=True)
def setup():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


def _sent_email(db, *, message_id="<abc@mail>", job_id=None, email_addr="hr@acme.com"):
    contact = Contact(name="HR", email=email_addr, source="sheet", email_valid=True,
                      status=ContactStatus.SENT)
    db.add(contact)
    db.flush()
    email = Email(contact_id=contact.id, job_id=job_id, account_label="A", subject="Hello",
                  body="body", status=EmailStatus.SENT, kind="outreach", message_id=message_id)
    db.add(email)
    db.commit()
    return contact, email


def test_is_bounce_detection():
    assert tracker.is_bounce("mailer-daemon@googlemail.com", "hi") is True
    assert tracker.is_bounce("postmaster@x.com", "hi") is True
    assert tracker.is_bounce("hr@acme.com", "Undelivered Mail Returned") is True
    assert tracker.is_bounce("hr@acme.com", "Re: hello") is False


def test_extract_bounce_recipient():
    msg = {"failed_recipients": ["hr@acme.com"]}
    assert tracker.extract_bounce_recipient(msg) == "hr@acme.com"

    msg2 = {"body": "Delivery to hr@beta.com failed; ignore mailer-daemon@google.com",
            "own_address": "me@gmail.com"}
    assert tracker.extract_bounce_recipient(msg2) == "hr@beta.com"


def test_is_opt_out():
    assert tracker.is_opt_out("no") is True
    assert tracker.is_opt_out("Unsubscribe") is True
    assert tracker.is_opt_out("No thanks.") is True
    assert tracker.is_opt_out("Thanks for reaching out, we will consider it.") is False


def test_handle_bounce_updates_statuses_and_suppresses():
    db = Session()
    contact, email = _sent_email(db)
    n = tracker.handle_bounce(db, {"failed_recipients": ["hr@acme.com"]})
    db.commit()
    assert n == "hr@acme.com"
    assert db.query(Email).first().status == EmailStatus.BOUNCED
    assert db.query(Contact).first().status == ContactStatus.BOUNCED
    assert db.query(Suppression).filter(Suppression.email == "hr@acme.com").first() is not None
    db.close()


def test_reply_matches_by_references_and_marks_replied():
    db = Session()
    job = Job(source="indeed", job_url="u", dedupe_hash="h", title="Dev",
              company_name="Acme", status=JobStatus.APPLIED)
    db.add(job)
    db.commit()
    contact, email = _sent_email(db, message_id="<orig@mail>", job_id=job.id)

    summary = tracker.poll_messages(
        db,
        [{"from_": "HR <hr@acme.com>", "subject": "Re: Hello",
          "references": ["<orig@mail>"], "body": "We'd love to talk"}],
    )
    assert summary["replies"] == 1
    assert db.query(Email).first().status == EmailStatus.REPLIED
    assert db.query(Job).first().status == JobStatus.REPLIED
    db.close()


def test_opt_out_reply_adds_suppression():
    db = Session()
    contact, email = _sent_email(db, message_id="<orig2@mail>")
    summary = tracker.poll_messages(
        db,
        [{"from_": "hr@acme.com", "subject": "Re: Hello",
          "in_reply_to": "<orig2@mail>", "body": "no"}],
    )
    assert summary["replies"] == 1
    assert summary["opt_outs"] == 0  # matched reply counts as reply, opt-out also suppressed
    assert db.query(Suppression).filter(Suppression.email == "hr@acme.com").first() is not None
    db.close()


def test_enqueue_followups_respects_flag_and_once_only():
    from datetime import datetime, timedelta, timezone

    db = Session()
    contact, email = _sent_email(db, message_id="<f@mail>")
    email.sent_at = datetime.now(timezone.utc) - timedelta(days=10)
    db.commit()

    cfg = {"sending": {"timezone": "Asia/Kolkata", "followups_enabled": False, "followup_after_days": 6}}
    assert tracker.enqueue_followups(db, cfg) == 0

    cfg["sending"]["followups_enabled"] = True
    assert tracker.enqueue_followups(db, cfg) == 1
    # Second call must not create another follow-up.
    assert tracker.enqueue_followups(db, cfg) == 0
    assert db.query(Email).filter(Email.kind == "followup").count() == 1
    db.close()

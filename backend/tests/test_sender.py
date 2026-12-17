import asyncio

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.models import (
    Account,
    Base,
    Contact,
    Email,
    EmailStatus,
    Run,
    RunStatus,
)
import backend.app.services.sender as sender

engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
Session = sessionmaker(bind=engine)

CONFIG = {
    "sending": {"timezone": "Asia/Kolkata", "window": "00:00-23:59", "days": [],
                "delay_seconds": [0, 0], "bounce_pause_threshold": 0.05, "bounce_window": 10},
    "accounts": {"A": {"ramp": {"days_1_3": 100}}, "B": {"ramp": {"days_1_3": 100}}},
}


@pytest.fixture(autouse=True)
def setup():
    Base.metadata.create_all(bind=engine)
    db = Session()
    db.add_all([Account(label="A", address="a@x.com", role="targeted", started_on=None),
                Account(label="B", address="b@x.com", role="bulk", started_on=None)])
    db.commit()
    db.close()
    yield
    Base.metadata.drop_all(bind=engine)


def _contact(db, email):
    c = Contact(name="HR", email=email, source="sheet", email_valid=True)
    db.add(c)
    db.commit()
    return c


def test_claim_is_exclusive():
    db = Session()
    c1 = _contact(db, "a@x.com")
    c2 = _contact(db, "b@x.com")
    e1 = Email(contact_id=c1.id, account_label="A", subject="s", body="b", status=EmailStatus.QUEUED, kind="outreach")
    e2 = Email(contact_id=c2.id, account_label="A", subject="s", body="b", status=EmailStatus.QUEUED, kind="outreach")
    db.add_all([e1, e2])
    db.commit()

    claimed1 = sender.claim_next_queued(db)
    claimed2 = sender.claim_next_queued(db)
    claimed3 = sender.claim_next_queued(db)

    ids = {claimed1.id, claimed2.id}
    assert ids == {e1.id, e2.id}
    assert claimed3 is None
    db.close()


def test_unique_contact_kind_day_allows_daily_repeat():
    db = Session()
    c = _contact(db, "dup@x.com")
    db.add(
        Email(
            contact_id=c.id,
            account_label="A",
            subject="s",
            body="b",
            status=EmailStatus.SENT,
            kind="outreach",
            day_key="2026-12-15",
        )
    )
    db.commit()
    # Same contact + kind + same day is blocked.
    db.add(
        Email(
            contact_id=c.id,
            account_label="A",
            subject="s2",
            body="b2",
            status=EmailStatus.QUEUED,
            kind="outreach",
            day_key="2026-12-15",
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

    # Same contact + kind + next day is allowed.
    db.add(
        Email(
            contact_id=c.id,
            account_label="A",
            subject="s3",
            body="b3",
            status=EmailStatus.QUEUED,
            kind="outreach",
            day_key="2026-12-16",
        )
    )
    db.commit()
    db.close()


def test_dry_run_loop_writes_one_eml_per_email(tmp_path, monkeypatch):
    monkeypatch.setattr(sender, "OUTBOX_DIR", tmp_path)
    monkeypatch.setattr(sender.settings, "DRY_RUN", True)

    db = Session()
    c1 = _contact(db, "a@x.com")
    c2 = _contact(db, "b@x.com")
    db.add_all([
        Email(contact_id=c1.id, account_label="A", subject="s", body="b", status=EmailStatus.QUEUED, kind="outreach"),
        Email(contact_id=c2.id, account_label="B", subject="s", body="b", status=EmailStatus.QUEUED, kind="outreach"),
    ])
    run = Run(status=RunStatus.RUNNING)
    db.add(run)
    db.commit()
    run_id = run.id
    db.close()

    asyncio.run(sender.run_sender(Session, run_id, CONFIG))

    files = sorted(p.name for p in tmp_path.glob("*.eml"))
    assert len(files) == 2

    db = Session()
    assert db.query(Email).filter(Email.status == EmailStatus.SENT).count() == 2
    assert db.get(Run, run_id).status == RunStatus.COMPLETED
    db.close()

    # Restart: nothing left to send, no new files (no duplicates).
    asyncio.run(sender.run_sender(Session, run_id, CONFIG))
    assert len(sorted(tmp_path.glob("*.eml"))) == 2


def test_bounce_streak_pauses_only_that_account():
    db = Session()
    account_a = db.query(Account).filter(Account.label == "A").first()
    c = _contact(db, "list@x.com")
    # 1 sent, 3 bounced out of 4 -> 75% > 5% threshold
    statuses = [EmailStatus.SENT, EmailStatus.BOUNCED, EmailStatus.BOUNCED, EmailStatus.BOUNCED]
    for i, st in enumerate(statuses):
        db.add(Email(contact_id=c.id if i == 0 else _contact(db, f"e{i}@x.com").id,
                     account_label="A", subject="s", body="b", status=st, kind=f"k{i}"))
    db.commit()

    paused = sender.evaluate_pause(db, account_a, CONFIG)
    assert paused is True
    assert account_a.paused is True

    account_b = db.query(Account).filter(Account.label == "B").first()
    assert account_b.paused is False
    db.close()

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.api.deps import get_db
from backend.app.services import tracker

router = APIRouter(prefix="/tracker", tags=["tracker"])


@router.post("/poll")
def poll_now(db: Session = Depends(get_db)):
    """Poll both Gmail inboxes once (bounces, replies, opt-outs)."""
    results = {}
    for label in ("A", "B"):
        results[label] = tracker.poll_account(db, label)
    return results


@router.post("/followups")
def enqueue_followups(db: Session = Depends(get_db)):
    created = tracker.enqueue_followups(db)
    return {"created": created}

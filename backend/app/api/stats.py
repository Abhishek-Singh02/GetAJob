from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.api.deps import get_db
from backend.app.models import Contact, Job, JobStatus
from backend.app.schemas import StatsOut

router = APIRouter(prefix="/stats", tags=["stats"])


@router.get("", response_model=StatsOut)
def get_stats(db: Session = Depends(get_db)):
    by_status = {
        status.value if hasattr(status, "value") else str(status): count
        for status, count in db.query(Job.status, func.count(Job.id)).group_by(Job.status).all()
    }
    return StatsOut(
        jobs_total=db.query(Job).count(),
        jobs_shortlisted=db.query(Job).filter(Job.status == JobStatus.SHORTLISTED).count(),
        contacts_total=db.query(Contact).count(),
        contacts_invalid=db.query(Contact).filter(Contact.email_valid.is_(False)).count(),
        by_status={str(k): v for k, v in by_status.items()},
    )

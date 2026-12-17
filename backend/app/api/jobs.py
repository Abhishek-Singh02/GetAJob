from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.api.deps import get_db
from backend.app.models import Job, JobStatus
from backend.app.schemas import JobOut, JobUpdate
from backend.app.services.company_match import link_jobs_to_companies
from backend.app.services.importer import (
    backfill_job_emails,
    create_contacts_from_job_emails,
)
from backend.app.services.matcher import (
    build_resume_profiles,
    score_ignored_jobs as score_ignored_jobs_service,
    score_pending_jobs,
)
from backend.app.services.scoring_worker import (
    count_pending,
    scoring_worker_state,
    start_scoring,
    stop_scoring,
)

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.post("/profiles/build")
def build_profiles(force: bool = Query(False), db: Session = Depends(get_db)):
    """Extract structured resume profiles (LLM) and cache them on the documents."""
    return build_resume_profiles(db, force=force)


@router.post("/score")
def score_jobs(limit: int = Query(20, le=200), db: Session = Depends(get_db)):
    """Score pending jobs against the cached resume profiles."""
    return score_pending_jobs(db, limit=limit)


@router.post("/score/ignored")
def score_ignored_jobs(limit: int = Query(20, le=200), db: Session = Depends(get_db)):
    """Reset previously ignored jobs and re-score them."""
    return score_ignored_jobs_service(db, limit=limit)


@router.post("/link-companies")
def link_companies(db: Session = Depends(get_db)):
    """Link scraped jobs to the imported sheet companies."""
    return link_jobs_to_companies(db)


@router.post("/create-job-post-contacts")
def create_job_post_contacts(db: Session = Depends(get_db)):
    """Create contacts from emails found in job postings."""
    return create_contacts_from_job_emails(db)


@router.post("/backfill-job-emails")
def backfill_job_emails_endpoint(db: Session = Depends(get_db)):
    """Extract emails from existing job descriptions scraped before email extraction."""
    return backfill_job_emails(db)


@router.get("/score/status")
def score_status():
    """Progress of the background scoring worker."""
    return scoring_worker_state()


@router.post("/score/start")
def score_start():
    """Start scoring every pending job in the background."""
    return start_scoring()


@router.post("/score/stop")
def score_stop():
    """Ask the background scoring worker to stop after the current job."""
    return stop_scoring()


@router.get("/count")
def count_jobs(
    status: str | None = Query(None),
    source: str | None = Query(None),
    company: str | None = Query(None),
    min_score: float | None = Query(None),
    db: Session = Depends(get_db),
):
    """Count the jobs matching the same filters as `GET /jobs`."""
    query = db.query(Job.id)
    if status:
        query = query.filter(Job.status == status)
    if source:
        query = query.filter(Job.source == source)
    if company:
        query = query.filter(Job.company_name.ilike(f"%{company}%"))
    if min_score is not None:
        query = query.filter(Job.score >= min_score)
    return {
        "total": query.count(),
        "pending_score": count_pending(),
    }


@router.get("", response_model=list[JobOut])
def list_jobs(
    status: str | None = Query(None),
    source: str | None = Query(None),
    company: str | None = Query(None),
    min_score: float | None = Query(None),
    limit: int = Query(100, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    query = db.query(Job)
    if status:
        query = query.filter(Job.status == status)
    if source:
        query = query.filter(Job.source == source)
    if company:
        query = query.filter(Job.company_name.ilike(f"%{company}%"))
    if min_score is not None:
        query = query.filter(Job.score >= min_score)
    query = query.order_by(Job.score.desc().nullslast(), Job.created_at.desc())
    return query.offset(offset).limit(limit).all()


@router.get("/{job_id}", response_model=JobOut)
def get_job(job_id: int, db: Session = Depends(get_db)):
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.patch("/{job_id}", response_model=JobOut)
def update_job(job_id: int, payload: JobUpdate, db: Session = Depends(get_db)):
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    if payload.status is not None:
        try:
            job.status = JobStatus(payload.status)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid status: {payload.status}")
    if payload.resume_choice is not None:
        if payload.resume_choice not in ("A", "B"):
            raise HTTPException(status_code=400, detail="resume_choice must be A or B")
        job.resume_choice = payload.resume_choice
    if payload.role_family is not None:
        job.role_family = payload.role_family

    db.commit()
    db.refresh(job)
    return job

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.api.deps import get_db
from backend.app.models import Email, EmailStatus
from backend.app.schemas import EmailOut, EmailUpdate

router = APIRouter(prefix="/emails", tags=["emails"])


@router.get("", response_model=list[EmailOut])
def list_emails(
    status: str | None = Query(None),
    limit: int = Query(100, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    query = db.query(Email)
    if status:
        query = query.filter(Email.status == status)
    return query.order_by(Email.id.desc()).offset(offset).limit(limit).all()


@router.patch("/{email_id}", response_model=EmailOut)
def update_email(email_id: int, payload: EmailUpdate, db: Session = Depends(get_db)):
    email = db.get(Email, email_id)
    if not email:
        raise HTTPException(status_code=404, detail="Email not found")
    if payload.skip:
        email.status = EmailStatus.SKIPPED
    if payload.subject is not None:
        email.subject = payload.subject
    if payload.body is not None:
        email.body = payload.body
    db.commit()
    db.refresh(email)
    return email

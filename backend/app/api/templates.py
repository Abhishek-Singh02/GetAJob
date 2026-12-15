from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.api.deps import get_db
from backend.app.models import Contact, Job, Template
from backend.app.schemas import (
    TemplateCreate,
    TemplateOut,
    TemplatePreviewOut,
    TemplatePreviewRequest,
    TemplateUpdate,
)
from backend.app.services import templates as templates_service

router = APIRouter(prefix="/templates", tags=["templates"])


@router.get("", response_model=list[TemplateOut])
def list_templates(
    kind: str | None = Query(None),
    role_family: str | None = Query(None),
    db: Session = Depends(get_db),
):
    query = db.query(Template)
    if kind:
        query = query.filter(Template.kind == kind)
    if role_family:
        query = query.filter(Template.role_family == role_family)
    return query.order_by(Template.name).all()


@router.post("", response_model=TemplateOut, status_code=201)
def create_template(payload: TemplateCreate, db: Session = Depends(get_db)):
    tmpl = Template(**payload.model_dump())
    db.add(tmpl)
    db.commit()
    db.refresh(tmpl)
    return tmpl


@router.get("/variables", response_model=list[str])
def list_variables():
    return templates_service.TEMPLATE_VARIABLES


@router.get("/{template_id}", response_model=TemplateOut)
def get_template(template_id: int, db: Session = Depends(get_db)):
    tmpl = db.get(Template, template_id)
    if not tmpl:
        raise HTTPException(status_code=404, detail="Template not found")
    return tmpl


@router.patch("/{template_id}", response_model=TemplateOut)
def update_template(template_id: int, payload: TemplateUpdate, db: Session = Depends(get_db)):
    tmpl = db.get(Template, template_id)
    if not tmpl:
        raise HTTPException(status_code=404, detail="Template not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(tmpl, field, value)
    db.commit()
    db.refresh(tmpl)
    return tmpl


@router.post("/{template_id}/preview", response_model=TemplatePreviewOut)
def preview_template(
    template_id: int,
    payload: TemplatePreviewRequest,
    db: Session = Depends(get_db),
):
    tmpl = db.get(Template, template_id)
    if not tmpl:
        raise HTTPException(status_code=404, detail="Template not found")

    job = db.get(Job, payload.job_id) if payload.job_id else None
    contact = db.get(Contact, payload.contact_id) if payload.contact_id else None

    context = templates_service.build_context(
        contact_name=(contact.name if contact else None)
        or (None if job else "Hiring Team"),
        company=(job.company_name if job else None)
        or (contact.role_title if contact else None),
        job_title=job.title if job else None,
        job_url=job.job_url if job else None,
        matched_keywords=(job.matched_keywords if job else None),
    )

    subject_src = payload.subject if payload.subject is not None else tmpl.subject
    body_src = payload.body_text if payload.body_text is not None else tmpl.body_text

    try:
        subject = templates_service.render(subject_src, context)
        body = templates_service.render(body_src, context)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"Render error: {e}")

    return TemplatePreviewOut(subject=subject, body=body)

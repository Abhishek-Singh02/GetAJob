"""Dashboard overview API: one call for everything the dashboard shows."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.api.deps import get_db
from backend.app.services.overview import build_overview

router = APIRouter(prefix="/overview", tags=["overview"])


@router.get("")
def get_overview(db: Session = Depends(get_db)):
    """Aggregated funnel, trend, campaign state and next-best actions."""
    return build_overview(db)

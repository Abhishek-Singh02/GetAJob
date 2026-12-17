from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.api.deps import get_db
from backend.app.schemas import QueueBuildOut, QueueItem
from backend.app.services import queue as queue_service

router = APIRouter(prefix="/queue", tags=["queue"])


@router.post("/build", response_model=QueueBuildOut)
def build_today_queue(db: Session = Depends(get_db)):
    result = queue_service.build_queue(db)
    return QueueBuildOut(
        created=[QueueItem(**item) for item in result.created],
        skipped=result.skipped,
        summary=result.summary,
    )

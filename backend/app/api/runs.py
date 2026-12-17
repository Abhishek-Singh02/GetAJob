import asyncio
from dataclasses import dataclass, field

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.api.deps import get_db
from backend.app.db import SessionLocal
from backend.app.models import Run, RunStatus
from backend.app.schemas import RunOut
from backend.app.services import queue as queue_service
from backend.app.services.sender import run_sender

router = APIRouter(prefix="/runs", tags=["runs"])


@dataclass
class _RunHandle:
    stop_event: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task | None = None


_ACTIVE: dict[int, _RunHandle] = {}


@router.post("/start", response_model=RunOut)
async def start_run(db: Session = Depends(get_db)):
    active = (
        db.query(Run)
        .filter(Run.status.in_([RunStatus.RUNNING, RunStatus.STOPPING]))
        .order_by(Run.id.desc())
        .first()
    )
    if active:
        handle = _ACTIVE.get(active.id)
        if handle and handle.task and not handle.task.done():
            # Genuinely running; refuse.
            raise HTTPException(status_code=409, detail="A run is already in progress")
        # Stale run (server restarted / task lost): mark stopped and proceed.
        active.status = RunStatus.STOPPED
        db.commit()

    run = Run(status=RunStatus.RUNNING)
    db.add(run)
    db.commit()
    db.refresh(run)

    handle = _RunHandle()
    handle.task = asyncio.create_task(run_sender(SessionLocal, run.id, stop_event=handle.stop_event))
    _ACTIVE[run.id] = handle
    return run


@router.post("/stop", response_model=RunOut)
def stop_run(db: Session = Depends(get_db)):
    run = (
        db.query(Run)
        .filter(Run.status.in_([RunStatus.RUNNING, RunStatus.STOPPING]))
        .order_by(Run.id.desc())
        .first()
    )
    if not run:
        raise HTTPException(status_code=404, detail="No active run")
    run.status = RunStatus.STOPPING
    db.commit()
    handle = _ACTIVE.get(run.id)
    if handle:
        handle.stop_event.set()
    else:
        # No in-memory task (server restarted); nothing to interrupt.
        run.status = RunStatus.STOPPED
        db.commit()
    return run


@router.get("/current", response_model=RunOut)
def current_run(db: Session = Depends(get_db)):
    run = db.query(Run).order_by(Run.id.desc()).first()
    if not run:
        raise HTTPException(status_code=404, detail="No runs yet")
    return run

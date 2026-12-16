"""
Background worker that scores pending jobs against the resume profiles.

Runs in a thread so the API stays responsive, and can be stopped mid-flight.
State lives in a module-level singleton so the API can report progress and
honour a stop request.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field

from backend.app.db import SessionLocal
from backend.app.models import Job, JobStatus
from backend.app.services.matcher import process_job

logger = logging.getLogger(__name__)

BATCH_SIZE = 20
POLL_SECONDS = 0.5


@dataclass
class ScoringState:
    running: bool = False
    stopping: bool = False
    thread: threading.Thread | None = None
    considered: int = 0
    scored: int = 0
    ignored: int = 0
    errors: int = 0
    reasons: dict[str, int] = field(default_factory=dict)
    started_at: float | None = None
    last_error: str | None = None

    def reset(self) -> None:
        self.considered = 0
        self.scored = 0
        self.ignored = 0
        self.errors = 0
        self.reasons = {}
        self.last_error = None

    def as_dict(self) -> dict:
        pending = count_pending()
        return {
            "running": self.running,
            "stopping": self.stopping,
            "considered": self.considered,
            "scored": self.scored,
            "ignored": self.ignored,
            "errors": self.errors,
            "reasons": dict(self.reasons),
            "pending": pending,
            "elapsed_seconds": round(time.monotonic() - self.started_at, 1)
            if self.started_at
            else 0,
            "last_error": self.last_error,
        }


_STATE = ScoringState()
_LOCK = threading.Lock()


def count_pending() -> int:
    db = SessionLocal()
    try:
        return (
            db.query(Job.id)
            .filter(Job.score.is_(None), Job.status.in_([JobStatus.NEW, JobStatus.SCORED]))
            .count()
        )
    finally:
        db.close()


def is_running() -> bool:
    return _STATE.running


def start() -> dict:
    """Start scoring every pending job. Returns the current state."""
    with _LOCK:
        if _STATE.running:
            return _STATE.as_dict()
        _STATE.reset()
        _STATE.running = True
        _STATE.stopping = False
        _STATE.started_at = time.monotonic()
        thread = threading.Thread(target=_run, name="scoring-worker", daemon=True)
        _STATE.thread = thread
        thread.start()
        return _STATE.as_dict()


def stop() -> dict:
    """Ask the worker to stop after the current job."""
    with _LOCK:
        if not _STATE.running:
            return _STATE.as_dict()
        _STATE.stopping = True
        return _STATE.as_dict()


def state() -> dict:
    return _STATE.as_dict()


def scoring_worker_state() -> dict:
    return state()


def start_scoring() -> dict:
    return start()


def stop_scoring() -> dict:
    return stop()


def _pending_ids(limit: int) -> list[int]:
    db = SessionLocal()
    try:
        return [
            row.id
            for row in db.query(Job.id)
            .filter(Job.score.is_(None), Job.status.in_([JobStatus.NEW, JobStatus.SCORED]))
            .order_by(Job.id.asc())
            .limit(limit)
            .all()
        ]
    finally:
        db.close()


def _run() -> None:
    try:
        while not _STATE.stopping:
            ids = _pending_ids(BATCH_SIZE)
            if not ids:
                break
            for job_id in ids:
                if _STATE.stopping:
                    break
                try:
                    result = process_job(job_id)
                except Exception as e:  # noqa: BLE001
                    _STATE.errors += 1
                    _STATE.reasons["error"] = _STATE.reasons.get("error", 0) + 1
                    _STATE.last_error = f"{type(e).__name__}: {e}"[:500]
                    logger.warning("Scoring job %s failed: %s", job_id, e)
                    continue

                _STATE.considered += 1
                outcome = result.get("outcome")
                if outcome == "scored":
                    _STATE.scored += 1
                elif outcome == "ignored":
                    _STATE.ignored += 1
                    reason = result.get("reason") or "other"
                    _STATE.reasons[reason] = _STATE.reasons.get(reason, 0) + 1
                elif outcome == "error":
                    _STATE.errors += 1
                    reason = result.get("reason") or "error"
                    _STATE.reasons[reason] = _STATE.reasons.get(reason, 0) + 1
    except Exception as e:  # noqa: BLE001
        _STATE.last_error = f"{type(e).__name__}: {e}"[:500]
        logger.exception("Scoring worker failed")
    finally:
        with _LOCK:
            _STATE.running = False
            _STATE.stopping = False

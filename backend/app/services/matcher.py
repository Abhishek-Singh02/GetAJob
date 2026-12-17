import json
import re
from pypdf import PdfReader
from backend.app.db import SessionLocal
from backend.app.models import Job, JobStatus, Document
from backend.app.schemas import ScoreOutput, ProfileJSON
from backend.app.services.llm import get_instructor_client
from backend.app.services.templates import clean_keywords
from backend.app.config import settings, config_yaml

_CTC_RE = re.compile(
    r"(?:\b(?:ctc|salary|package|compensation|pay|lpa|lakhs?\b|inr|₹|rs\.?)\D{0,40}?)?"
    r"(\d+(?:[.,]\d+)?)\s*[-–to]\s*(\d+(?:[.,]\d+)?)\s*(?:lpa|lakhs?|lac|inr|₹|rs\.?)?\b",
    re.IGNORECASE,
)
_SINGLE_CTC_RE = re.compile(
    r"(?:\b(?:ctc|salary|package|compensation|pay|lpa|lakhs?\b|inr|₹|rs\.?)\D{0,40}?)?"
    r"(\d+(?:[.,]\d+)?)\s*(?:lpa|lakhs?|lac|inr|₹|rs\.?)?\b",
    re.IGNORECASE,
)


def extract_ctc(text: str) -> tuple[float | None, float | None]:
    """Parse "X-Y LPA" style CTC bounds from free text, returning annual INR."""
    if not text:
        return None, None
    m = _CTC_RE.search(text)
    if m:
        lo = _parse_lpa(m.group(1))
        hi = _parse_lpa(m.group(2))
        if lo is not None and hi is not None and lo <= hi:
            return lo * 100000.0, hi * 100000.0
    m = _SINGLE_CTC_RE.search(text)
    if m:
        val = _parse_lpa(m.group(1))
        if val is not None:
            return val * 100000.0, val * 100000.0
    return None, None


def _parse_lpa(token: str) -> float | None:
    try:
        return float(token.replace(",", ""))
    except (TypeError, ValueError):
        return None


def extract_profile_from_pdf(pdf_path: str) -> ProfileJSON:
    reader = PdfReader(pdf_path)
    text = ""
    for page in reader.pages:
        text += page.extract_text() or ""

    client = get_instructor_client()
    profile = client.chat.completions.create(
        model=settings.LLM_MODEL_FAST,
        response_model=ProfileJSON,
        messages=[
            {
                "role": "user",
                "content": (
                    "Extract a structured resume profile from this text. "
                    "Return skills, target titles, years of experience, domains, "
                    "and the role families this candidate fits.\n\n" + text
                ),
            }
        ],
    )
    return profile


def prefilter_job(job: Job, profiles: dict) -> tuple[int, list[str]]:
    text = f"{job.title or ''} {job.description or ''}".lower()
    hits = 0
    matched: list[str] = []
    for profile in profiles.values():
        if not profile:
            continue
        for skill in profile.get("skills", []):
            if skill.lower() in text:
                hits += 1
                matched.append(skill)
    return hits, matched


def score_job(job: Job, profiles: dict) -> ScoreOutput:
    client = get_instructor_client()
    choices = sorted(_resume_choices(profiles))
    prompt = (
        "Score this job for fit based on the resume profile(s).\n"
        f"Job: {job.title} - {job.company_name}\n"
        f"Description: {(job.description or '')[:2000]}\n"
        f"Profiles: {json.dumps(profiles)}\n"
        f"resume_choice must be exactly one of {choices} - pick the resume that "
        "fits the role best. Use 'A' for frontend-heavy roles and 'B' for "
        "fullstack roles unless the job description clearly says otherwise.\n"
        "matched_keywords must contain only short concrete technology or skill "
        "names (for example React, TypeScript, NestJS, PostgreSQL, Docker). "
        "Never include sentences, years of experience, titles or phrases longer "
        "than three words. Return at most 8 keywords."
    )
    return client.chat.completions.create(
        model=settings.LLM_MODEL_FAST,
        response_model=ScoreOutput,
        messages=[{"role": "user", "content": prompt}],
    )


def _resume_choices(profiles: dict) -> set[str]:
    """Map document labels (resume_a / resume_b) to the A/B choices."""
    choices = set()
    for label in profiles:
        low = label.lower()
        if "a" in low.rsplit("_", 1)[-1]:
            choices.add("A")
        elif "b" in low.rsplit("_", 1)[-1]:
            choices.add("B")
    return choices or {"A"}


def location_matches(job: Job, config: dict | None = None) -> bool:
    """True when the job is in a target location (Pune) or explicitly remote."""
    cfg = config or config_yaml
    matching = cfg.get("matching") or {}
    targets = [t.lower() for t in (matching.get("target_locations") or [])]
    if not targets:
        return True
    if job.is_remote:
        return True
    location = (job.location or "").lower().strip()
    if not location:
        return False
    if any(t in location for t in targets):
        return True
    # Broader administrative regions that contain the target city.
    regions = [r.lower() for r in (matching.get("target_location_regions") or [])]
    return any(r in location for r in regions)


def role_matches(job: Job, config: dict | None = None) -> bool:
    """True when the title maps to one of the target role families."""
    cfg = config or config_yaml
    families = (cfg.get("matching") or {}).get("target_role_keywords") or {}
    if not families:
        return True
    title = (job.title or "").lower()
    if not title:
        return False
    return any(
        any(kw in title for kw in kws) for kws in families.values() if kws
    )


def salary_matches(job: Job, config: dict | None = None) -> bool:
    """Salary gate: reject when the posted range does not overlap the target band.

    A job matches when its [salary_min, salary_max] overlaps
    [min_ctc_lpa, max_ctc_lpa]. With no posted salary there is nothing to gate,
    so the job passes through.
    """
    cfg = config or config_yaml
    matching = cfg.get("matching") or {}
    floor = float(matching.get("min_ctc_lpa") or 0.0)
    ceiling = float(matching.get("max_ctc_lpa") or float("inf"))
    if floor == 0.0 and ceiling == float("inf"):
        return True
    posted_min = (
        float(job.salary_min) / 100000.0 if job.salary_min is not None else None
    )
    posted_max = (
        float(job.salary_max) / 100000.0 if job.salary_max is not None else None
    )
    if posted_min is None and posted_max is None:
        return True
    if posted_min is not None and posted_max is not None:
        return posted_max >= floor and posted_min <= ceiling
    if posted_max is not None:
        return posted_max >= floor
    return posted_min <= ceiling


def process_job(job_id: int) -> dict:
    """
    Score one job against the resume profiles.

    Returns an outcome dict so callers can explain what happened:
    {"outcome": "scored"|"ignored"|"error"|"missing"|"already_scored",
     "reason": "location"|"role"|"salary"|"keywords"|"profiles"|None}
    """
    db = SessionLocal()
    try:
        job = db.get(Job, job_id)
        if not job:
            return {"outcome": "missing", "reason": None}
        if job.score is not None:
            return {"outcome": "already_scored", "reason": None}

        docs = db.query(Document).all()
        profiles = {d.label: d.profile_json for d in docs if d.profile_json}

        matching_cfg = config_yaml.get("matching", {})

        if not location_matches(job):
            job.status = JobStatus.IGNORED
            job.score_reason = f"Location '{job.location}' is outside the target locations"
            db.commit()
            return {"outcome": "ignored", "reason": "location"}

        if not role_matches(job):
            job.status = JobStatus.IGNORED
            job.score_reason = f"Title '{job.title}' is outside the target role families"
            db.commit()
            return {"outcome": "ignored", "reason": "role"}

        # Populate salary bounds from the description when JobSpy left them empty,
        # so the CTC gate actually fires on more jobs.
        if job.salary_min is None and job.salary_max is None:
            parsed_min, parsed_max = extract_ctc(job.description or "")
            if parsed_min is not None:
                job.salary_min = parsed_min
            if parsed_max is not None:
                job.salary_max = parsed_max
            if parsed_min is not None or parsed_max is not None:
                db.flush()

        if not salary_matches(job):
            job.status = JobStatus.IGNORED
            job.score_reason = f"Salary range does not overlap the target band "
            f"{matching_cfg.get('min_ctc_lpa')}-{matching_cfg.get('max_ctc_lpa')} LPA"
            db.commit()
            return {"outcome": "ignored", "reason": "salary"}

        if not profiles:
            return {"outcome": "error", "reason": "profiles"}

        hits, _matched = prefilter_job(job, profiles)
        if hits < matching_cfg.get("prefilter_min_keyword_hits", 2):
            job.status = JobStatus.IGNORED
            job.score_reason = f"Only {hits} profile keyword hit(s); needs {matching_cfg.get('prefilter_min_keyword_hits', 2)}"
            db.commit()
            return {"outcome": "ignored", "reason": "keywords"}

        profile_json = {k: v for k, v in profiles.items() if k.startswith("resume")}
        if not profile_json:
            profile_json = profiles
        score_data = score_job(job, profile_json)

        job.score = score_data.score
        job.score_reason = score_data.reason
        job.matched_keywords = clean_keywords(score_data.matched_keywords)
        job.role_family = score_data.role_family.value
        job.resume_choice = score_data.resume_choice

        if job.score >= matching_cfg.get("min_score_to_queue", 70):
            job.status = JobStatus.SHORTLISTED
        else:
            job.status = JobStatus.SCORED

        db.commit()
        return {"outcome": "scored", "reason": None}
    finally:
        db.close()


def build_resume_profiles(db: Session, force: bool = False) -> dict[str, str]:
    """
    Extract a structured profile for every resume document and store it on the
    Document row. Returns {label: outcome}.
    """
    outcomes: dict[str, str] = {}
    for doc in db.query(Document).all():
        if not doc.path or not doc.label.startswith("resume"):
            continue
        if doc.profile_json and not force:
            outcomes[doc.label] = "cached"
            continue
        try:
            profile = extract_profile_from_pdf(doc.path)
        except Exception as e:  # noqa: BLE001
            outcomes[doc.label] = f"error: {type(e).__name__}: {e}"
            continue
        doc.profile_json = profile.model_dump()
        outcomes[doc.label] = "ok"
    db.commit()
    return outcomes


def score_pending_jobs(db: Session, limit: int = 20) -> dict:
    """
    Score jobs that have not been scored yet (status NEW or SCORED).

    Jobs whose previous score attempt errored are NOT marked ignored — they
    keep their status so they can be retried on the next run.

    Returns the counts plus a `reasons` breakdown so the UI can explain why a
    run produced no scores.
    """
    ids = [
        row.id
        for row in db.query(Job.id)
        .filter(Job.score.is_(None), Job.status.in_([JobStatus.NEW, JobStatus.SCORED]))
        .order_by(Job.id.asc())
        .limit(limit)
        .all()
    ]
    scored = 0
    ignored = 0
    errors = 0
    reasons: dict[str, int] = {}
    for job_id in ids:
        try:
            result = process_job(job_id)
        except Exception:  # noqa: BLE001
            errors += 1
            reasons["error"] = reasons.get("error", 0) + 1
            continue
        outcome = result.get("outcome")
        if outcome == "scored":
            scored += 1
        elif outcome == "ignored":
            ignored += 1
            reason = result.get("reason") or "other"
            reasons[reason] = reasons.get(reason, 0) + 1
        elif outcome == "error":
            errors += 1
            reason = result.get("reason") or "error"
            reasons[reason] = reasons.get(reason, 0) + 1
    return {
        "considered": len(ids),
        "scored": scored,
        "ignored": ignored,
        "errors": errors,
        "reasons": reasons,
    }


def score_ignored_jobs(db: Session, limit: int = 20) -> dict:
    """
    Reset previously ignored jobs back to NEW so they can be re-scored.

    This is useful when a scoring run failed part-way because of an LLM rate
    limit — those jobs were left untouched and remain retryable. Returns the
    same shape as score_pending_jobs.
    """
    ids = [
        row.id
        for row in db.query(Job.id)
        .filter(Job.status == JobStatus.IGNORED)
        .order_by(Job.id.asc())
        .limit(limit)
        .all()
    ]
    for job_id in ids:
        job = db.get(Job, job_id)
        if job:
            job.status = JobStatus.NEW
            job.score = None
            job.score_reason = None
    db.commit()
    return score_pending_jobs(db, limit=limit)

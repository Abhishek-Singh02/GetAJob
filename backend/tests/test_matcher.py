from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.models import Base, Job, Document, JobStatus
from backend.app.schemas import ScoreOutput, RoleFamily

TEST_DATABASE_URL = "sqlite:///:memory:"
engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=__import__("sqlalchemy").pool.StaticPool,
)
TestSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(autouse=True)
def setup_db():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


def test_prefilter_job_counts_hits():
    from backend.app.services.matcher import prefilter_job

    job = Job(title="Python Developer", description="Must know FastAPI")
    hits, matched = prefilter_job(job, {"a": {"skills": ["python", "fastapi"]}})
    assert hits == 2
    assert set(matched) == {"python", "fastapi"}


def test_process_job_ignored_below_prefilter(monkeypatch):
    import backend.app.services.matcher as matcher

    monkeypatch.setattr(matcher, "SessionLocal", TestSession)

    db = TestSession()
    db.add(Document(label="resume_a", profile_json={"skills": ["python", "fastapi"]}))
    job = Job(
        source="indeed",
        job_url="u1",
        dedupe_hash="h1",
        title="Senior Frontend Engineer",
        company_name="Food Co",
        location="Pune, India",
        description="Cooking only",
        status=JobStatus.NEW,
    )
    db.add(job)
    db.commit()
    job_id = job.id
    db.close()

    result = matcher.process_job(job_id)

    db = TestSession()
    stored = db.get(Job, job_id)
    assert stored.status == JobStatus.IGNORED
    assert stored.score is None
    assert result["outcome"] == "ignored"
    assert result["reason"] == "keywords"
    db.close()


def test_process_job_scores_and_shortlists(monkeypatch):
    import backend.app.services.matcher as matcher

    monkeypatch.setattr(matcher, "SessionLocal", TestSession)

    db = TestSession()
    db.add(Document(label="resume_a", profile_json={"skills": ["python", "fastapi"]}))
    job = Job(
        source="indeed",
        job_url="u2",
        dedupe_hash="h2",
        title="Backend Engineer",
        company_name="Tech Co",
        location="Pune, India",
        description="Python and FastAPI role",
        status=JobStatus.NEW,
    )
    db.add(job)
    db.commit()
    job_id = job.id
    db.close()

    fake_client = MagicMock()
    fake_client.chat.completions.create.return_value = ScoreOutput(
        score=85,
        reason="Strong match",
        matched_keywords=["python", "fastapi"],
        role_family=RoleFamily.BACKEND,
        resume_choice="A",
        red_flags=[],
    )
    monkeypatch.setattr(matcher, "get_instructor_client", lambda: fake_client)

    matcher.process_job(job_id)

    db = TestSession()
    stored = db.get(Job, job_id)
    assert stored.score == 85
    assert stored.status == JobStatus.SHORTLISTED
    assert stored.resume_choice == "A"
    db.close()


def test_location_gate_rejects_non_target_city():
    from backend.app.services.matcher import location_matches

    assert location_matches(Job(title="x", location="Pune, India")) is True
    assert location_matches(Job(title="x", location="MH, India")) is True
    assert location_matches(Job(title="x", location="Bengaluru, India")) is False
    assert location_matches(Job(title="x", location="Remote, India")) is True
    assert location_matches(Job(title="x", location="", is_remote=True)) is True


def test_role_gate_only_allows_target_families():
    from backend.app.services.matcher import role_matches

    assert role_matches(Job(title="Senior Frontend Engineer")) is True
    assert role_matches(Job(title="Full Stack Developer")) is True
    assert role_matches(Job(title="Back End Engineer")) is True
    assert role_matches(Job(title="Senior Software Engineer")) is True
    assert role_matches(Job(title="Data Engineer")) is False
    assert role_matches(Job(title="Marketing Executive")) is False


def test_matched_keywords_are_cleaned():
    from backend.app.services.templates import clean_keywords

    raw = [
        "React",
        "TypeScript",
        "Node.js",
        "6 years of software development experience",
        "Senior Software Engineer",
        "React",
        "Some very long sentence that goes on and on and should be dropped entirely",
        "Docker",
    ]
    cleaned = clean_keywords(raw)
    assert cleaned == ["React", "TypeScript", "Node.js", "Docker"]


def test_score_output_rejects_invalid_resume_choice():
    import pydantic

    with pytest.raises(pydantic.ValidationError):
        ScoreOutput(
            score=80,
            reason="x",
            matched_keywords=["react"],
            role_family=RoleFamily.FRONTEND,
            resume_choice="Strong Match",
            red_flags=[],
        )


def test_salary_gate_overlap():
    from backend.app.services.matcher import salary_matches
    from backend.app.config import config_yaml

    config = config_yaml
    # 18-20 band.
    assert salary_matches(Job(title="x", salary_min=1800000, salary_max=2000000)) is True
    assert salary_matches(Job(title="x", salary_min=1500000, salary_max=1900000)) is True
    assert salary_matches(Job(title="x", salary_min=1800000, salary_max=2200000)) is True
    # Below floor: nothing reaches 18.
    assert salary_matches(Job(title="x", salary_min=1000000, salary_max=1400000)) is False
    # Above ceiling: nothing under 30.
    assert salary_matches(Job(title="x", salary_min=3500000, salary_max=4000000)) is False
    # No salary at all passes through.
    assert salary_matches(Job(title="x")) is True
    assert salary_matches(Job(title="x", salary_min=None, salary_max=None)) is True
    # Only a max: pass if it reaches the floor.
    assert salary_matches(Job(title="x", salary_max=2000000)) is True
    assert salary_matches(Job(title="x", salary_max=1000000)) is False
    # Only a min: pass if it does not exceed the ceiling.
    assert salary_matches(Job(title="x", salary_min=1900000)) is True
    assert salary_matches(Job(title="x", salary_min=3500000)) is False


def test_extract_ctc_range():
    from backend.app.services.matcher import extract_ctc

    assert extract_ctc("CTC 18-22 LPA") == (1800000.0, 2200000.0)
    assert extract_ctc("Salary: ₹20-25 lakhs per annum") == (2000000.0, 2500000.0)
    assert extract_ctc("15-18 lpa") == (1500000.0, 1800000.0)


def test_extract_ctc_single():
    from backend.app.services.matcher import extract_ctc

    assert extract_ctc("CTC 20 LPA") == (2000000.0, 2000000.0)
    assert extract_ctc("salary 12 lakhs") == (1200000.0, 1200000.0)


def test_extract_ctc_none():
    from backend.app.services.matcher import extract_ctc

    assert extract_ctc("No salary mentioned") == (None, None)
    assert extract_ctc("") == (None, None)
    assert extract_ctc(None) == (None, None)

from sqlalchemy import Column, Integer, String, Boolean, DateTime, Float, ForeignKey, JSON, Enum, Text, UniqueConstraint
from sqlalchemy.sql import func
from .db import Base
import enum

class JobStatus(str, enum.Enum):
    NEW = "new"
    SCORED = "scored"
    SHORTLISTED = "shortlisted"
    QUEUED = "queued"
    APPLIED = "applied"
    REPLIED = "replied"
    REJECTED = "rejected"
    IGNORED = "ignored"

class ContactStatus(str, enum.Enum):
    NEW = "new"
    QUEUED = "queued"
    SENT = "sent"
    REPLIED = "replied"
    BOUNCED = "bounced"
    SUPPRESSED = "suppressed"

class EmailStatus(str, enum.Enum):
    QUEUED = "queued"
    SENDING = "sending"
    SENT = "sent"
    FAILED = "failed"
    BOUNCED = "bounced"
    REPLIED = "replied"
    SKIPPED = "skipped"

class RunStatus(str, enum.Enum):
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"
    COMPLETED = "completed"
    PAUSED = "paused"


class ScrapeRunStatus(str, enum.Enum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class ScrapeSourceStatus(str, enum.Enum):
    PENDING = "pending"
    OK = "ok"
    ERROR = "error"
    DISABLED = "disabled"

class Job(Base):
    __tablename__ = "jobs"
    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    source = Column(String, index=True)
    job_url = Column(String, unique=True, index=True)
    dedupe_hash = Column(String, unique=True, index=True)
    title = Column(String)
    company_name = Column(String)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=True)
    scrape_source_id = Column(Integer, ForeignKey("scrape_sources.id"), nullable=True, index=True)
    location = Column(String)
    is_remote = Column(Boolean, default=False)
    description = Column(Text)
    date_posted = Column(DateTime)
    salary_min = Column(Float, nullable=True)
    salary_max = Column(Float, nullable=True)
    emails_found = Column(JSON, nullable=True)
    keyword_hits = Column(Integer, default=0)
    score = Column(Float, nullable=True)
    score_reason = Column(Text, nullable=True)
    matched_keywords = Column(JSON, nullable=True)
    role_family = Column(String, nullable=True)
    resume_choice = Column(String, nullable=True) # A or B
    status = Column(Enum(JobStatus), default=JobStatus.NEW)

class Company(Base):
    __tablename__ = "companies"
    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    name = Column(String)
    normalized_name = Column(String, unique=True, index=True)
    domain = Column(String, nullable=True)
    notes = Column(Text, nullable=True)

class Contact(Base):
    __tablename__ = "contacts"
    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    company_id = Column(Integer, ForeignKey("companies.id"))
    name = Column(String, nullable=True)
    email = Column(String, unique=True, index=True)
    role_title = Column(String, nullable=True)
    email_valid = Column(Boolean, default=True)
    mx_ok = Column(Boolean, default=True)
    is_role_address = Column(Boolean, default=False)
    validated_at = Column(DateTime(timezone=True), nullable=True)
    source = Column(String) # sheet, job_post, manual
    assigned_account = Column(String, nullable=True) # A or B
    status = Column(Enum(ContactStatus), default=ContactStatus.NEW)

class Account(Base):
    __tablename__ = "accounts"
    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    label = Column(String, unique=True) # A or B
    address = Column(String)
    role = Column(String) # targeted, bulk
    sent_total = Column(Integer, default=0)
    started_on = Column(DateTime)
    paused = Column(Boolean, default=False)
    paused_reason = Column(String, nullable=True)
    daily_cap_override = Column(Integer, nullable=True)

class Document(Base):
    __tablename__ = "documents"
    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    label = Column(String, unique=True) # resume_a, resume_b, cover_a, cover_b
    path = Column(String)
    profile_json = Column(JSON, nullable=True)
    role_families = Column(JSON, nullable=True)

class Template(Base):
    __tablename__ = "templates"
    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    name = Column(String)
    role_family = Column(String)
    kind = Column(String) # application, outreach, followup
    subject = Column(String)
    body_text = Column(Text)
    body_html = Column(Text, nullable=True)
    active = Column(Boolean, default=True)

class Email(Base):
    __tablename__ = "emails"
    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    contact_id = Column(Integer, ForeignKey("contacts.id"))
    job_id = Column(Integer, ForeignKey("jobs.id"), nullable=True)
    account_label = Column(String)
    template_id = Column(Integer, ForeignKey("templates.id"))
    resume_doc_id = Column(Integer, ForeignKey("documents.id"))
    cover_doc_id = Column(Integer, ForeignKey("documents.id"))
    subject = Column(String)
    body = Column(Text)
    message_id = Column(String, nullable=True)
    thread_key = Column(String, nullable=True)
    status = Column(Enum(EmailStatus), default=EmailStatus.QUEUED)
    error = Column(Text, nullable=True)
    scheduled_for = Column(DateTime)
    sent_at = Column(DateTime, nullable=True)
    kind = Column(String)
    day_key = Column(String, nullable=True, index=True)
    
    __table_args__ = (UniqueConstraint('contact_id', 'kind', 'day_key', name='_contact_kind_uc'),)

class Run(Base):
    __tablename__ = "runs"
    id = Column(Integer, primary_key=True, index=True)
    started_at = Column(DateTime(timezone=True), server_default=func.now())
    ended_at = Column(DateTime, nullable=True)
    status = Column(Enum(RunStatus), default=RunStatus.RUNNING)
    sent_count = Column(Integer, default=0)
    failed_count = Column(Integer, default=0)
    pause_reason = Column(String, nullable=True)

class Suppression(Base):
    __tablename__ = "suppressions"
    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    email = Column(String, unique=True, index=True)
    reason = Column(String) # unsubscribe, bounce, manual

class Setting(Base):
    __tablename__ = "settings"
    id = Column(Integer, primary_key=True, index=True)
    key = Column(String, unique=True, index=True)
    value = Column(JSON)


class ScrapeSource(Base):
    """A job source the scraper can pull from: a job board, an ATS board or a
    company career page."""

    __tablename__ = "scrape_sources"
    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    kind = Column(String, default="portal")  # portal | ats | career_page
    provider = Column(String, default="")  # greenhouse, lever, ashby, ...
    name = Column(String, unique=True, index=True)
    url = Column(String, nullable=True)
    ats_type = Column(String, nullable=True)
    ats_slug = Column(String, nullable=True)
    etag = Column(String, nullable=True)
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=True)
    enabled = Column(Boolean, default=True)
    status = Column(String, default="pending")
    last_run_at = Column(DateTime(timezone=True), nullable=True)
    last_status = Column(String, nullable=True)
    last_error = Column(Text, nullable=True)
    last_inserted = Column(Integer, default=0)
    total_inserted = Column(Integer, default=0)
    jobs_found = Column(Integer, default=0)
    jobs_inserted = Column(Integer, default=0)
    notes = Column(Text, nullable=True)


class ScrapeRun(Base):
    """One scrape execution: what ran, what it found and what it inserted."""

    __tablename__ = "scrape_runs"
    id = Column(Integer, primary_key=True, index=True)
    started_at = Column(DateTime(timezone=True), server_default=func.now())
    ended_at = Column(DateTime(timezone=True), nullable=True)
    status = Column(String, default="running")
    trigger = Column(String, default="manual")  # manual | scheduler
    inserted = Column(Integer, default=0)
    found = Column(Integer, default=0)
    sources_ok = Column(Integer, default=0)
    sources_failed = Column(Integer, default=0)
    duration_seconds = Column(Float, nullable=True)
    detail = Column(JSON, nullable=True)
    error = Column(Text, nullable=True)

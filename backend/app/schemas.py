from datetime import datetime
from enum import Enum
from typing import Any, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


# ---------------------------------------------------------------------------
# LLM / matching schemas
# ---------------------------------------------------------------------------
class RoleFamily(str, Enum):
    FRONTEND = "frontend"
    FULLSTACK = "fullstack"
    BACKEND = "backend"
    DEVOPS = "devops"


class ProfileJSON(BaseModel):
    skills: List[str]
    titles: List[str]
    years: int
    domains: List[str]
    role_families: List[RoleFamily]


class ScoreOutput(BaseModel):
    score: int = Field(..., ge=0, le=100)
    reason: str
    matched_keywords: List[str]
    role_family: RoleFamily
    resume_choice: Literal["A", "B"]
    red_flags: List[str]


# ---------------------------------------------------------------------------
# API schemas
# ---------------------------------------------------------------------------
class ORMBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class JobOut(ORMBase):
    id: int
    created_at: Optional[datetime] = None
    source: Optional[str] = None
    job_url: Optional[str] = None
    title: Optional[str] = None
    company_name: Optional[str] = None
    location: Optional[str] = None
    is_remote: bool = False
    description: Optional[str] = None
    score: Optional[float] = None
    score_reason: Optional[str] = None
    matched_keywords: Optional[List[str]] = None
    role_family: Optional[str] = None
    resume_choice: Optional[str] = None
    status: str


class JobUpdate(BaseModel):
    status: Optional[str] = None
    resume_choice: Optional[str] = None
    role_family: Optional[str] = None


class ContactOut(ORMBase):
    id: int
    company_id: Optional[int] = None
    company_name: Optional[str] = None
    name: Optional[str] = None
    email: str
    role_title: Optional[str] = None
    email_valid: bool
    mx_ok: bool
    is_role_address: bool
    validated_at: Optional[datetime] = None
    source: Optional[str] = None
    assigned_account: Optional[str] = None
    status: str


class CompanyOut(ORMBase):
    id: int
    name: Optional[str] = None
    normalized_name: Optional[str] = None
    domain: Optional[str] = None
    notes: Optional[str] = None
    contact_count: int = 0
    valid_contact_count: int = 0
    queued_count: int = 0
    sent_count: int = 0
    replied_count: int = 0
    bounced_count: int = 0
    new_contact_count: int = 0
    contacted_today: int = 0
    emails_today: int = 0
    last_contacted_at: Optional[datetime] = None
    job_count: int = 0
    shortlisted_jobs: int = 0


class CompanyListOut(BaseModel):
    total: int
    items: List[CompanyOut]


class TemplateOut(ORMBase):
    id: int
    name: str
    role_family: Optional[str] = None
    kind: str
    subject: str
    body_text: str
    body_html: Optional[str] = None
    active: bool


class TemplateCreate(BaseModel):
    name: str
    role_family: Optional[str] = None
    kind: str
    subject: str
    body_text: str
    body_html: Optional[str] = None
    active: bool = True


class TemplateUpdate(BaseModel):
    name: Optional[str] = None
    role_family: Optional[str] = None
    kind: Optional[str] = None
    subject: Optional[str] = None
    body_text: Optional[str] = None
    body_html: Optional[str] = None
    active: Optional[bool] = None


class TemplatePreviewRequest(BaseModel):
    job_id: Optional[int] = None
    contact_id: Optional[int] = None
    subject: Optional[str] = None
    body_text: Optional[str] = None


class TemplatePreviewOut(BaseModel):
    subject: str
    body: str


class AccountOut(ORMBase):
    id: int
    label: str
    address: str
    role: Optional[str] = None
    sent_total: int = 0
    paused: bool = False
    paused_reason: Optional[str] = None
    daily_cap_override: Optional[int] = None


class AccountUpdate(BaseModel):
    paused: Optional[bool] = None
    paused_reason: Optional[str] = None
    daily_cap_override: Optional[int] = None


class ImportRequest(BaseModel):
    column_mapping: dict[str, str]


class ImportResult(BaseModel):
    inserted: int
    rows: int
    domains: int


class ScrapeResult(BaseModel):
    inserted: int
    sites: dict[str, int]
    errors: dict[str, str]


class StatsOut(BaseModel):
    jobs_total: int
    jobs_shortlisted: int
    contacts_total: int
    contacts_invalid: int
    by_status: dict[str, int]


class SettingsOut(BaseModel):
    config: dict[str, Any]


class SettingsUpdate(BaseModel):
    key: str
    value: Any


# ---------------------------------------------------------------------------
# Queue / emails / runs
# ---------------------------------------------------------------------------
class QueueItem(BaseModel):
    email_id: int
    account: str
    contact_id: int
    contact_email: str
    contact_name: Optional[str] = None
    company: Optional[str] = None
    job_id: Optional[int] = None
    job_title: Optional[str] = None
    kind: str
    subject: str
    body: str


class QueueBuildOut(BaseModel):
    created: list[QueueItem]
    skipped: dict[str, int]
    summary: dict[str, Any] = Field(default_factory=dict)


class EmailOut(ORMBase):
    id: int
    contact_id: int
    job_id: Optional[int] = None
    account_label: str
    subject: str
    body: str
    status: str
    kind: str
    error: Optional[str] = None
    sent_at: Optional[datetime] = None


class EmailUpdate(BaseModel):
    subject: Optional[str] = None
    body: Optional[str] = None
    skip: Optional[bool] = None


class RunOut(ORMBase):
    id: int
    status: str
    sent_count: int = 0
    failed_count: int = 0
    pause_reason: Optional[str] = None
    started_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None

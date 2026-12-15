"""Jinja2 template rendering and variable handling."""

from __future__ import annotations

import re

from jinja2 import Environment, StrictUndefined, meta

from backend.app.config import config_yaml

_env = Environment(autoescape=False, undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)

MAX_KEYWORDS = 8
_KEYWORD_MAX_LEN = 32
_KEYWORD_STOPWORDS = (
    "years",
    "experience",
    "engineer",
    "developer",
    "salary",
    "lpa",
    "ctc",
)

TEMPLATE_VARIABLES = [
    "hr_first_name",
    "company",
    "job_title",
    "job_url",
    "matched_keywords",
    "sender_name",
    "sender_title",
    "sender_phone",
    "sender_email",
    "sender_location",
    "sender_remote",
    "sender_years",
    "expected_ctc",
    "notice_period",
    "roles",
    "stack",
    "highlights",
    "target_companies",
    "portfolio_url",
    "github_url",
    "linkedin_url",
]


def extract_variables(template_str: str) -> list[str]:
    """Return the set of variables referenced by a Jinja2 template string."""
    ast = _env.parse(template_str)
    return sorted(meta.find_undeclared_variables(ast))


def hr_first_name(full_name: str | None) -> str:
    if not full_name:
        return "there"
    first = re.split(r"\s+", full_name.strip())[0]
    return first or "there"


def clean_keywords(keywords: list[str] | None) -> list[str]:
    """Keep only short, concrete skill terms - drop sentences and noise."""
    out: list[str] = []
    seen: set[str] = set()
    for raw in keywords or []:
        kw = str(raw).strip().strip(".;,")
        if not kw or len(kw) > _KEYWORD_MAX_LEN:
            continue
        if any(s in kw.lower() for s in _KEYWORD_STOPWORDS):
            continue
        if " " in kw and not kw.replace("+", "").replace(".", "").isalnum():
            continue
        low = kw.lower()
        if low in seen:
            continue
        seen.add(low)
        out.append(kw)
        if len(out) >= MAX_KEYWORDS:
            break
    return out


def _profile() -> dict:
    """Candidate profile from config.yaml, with any DB-saved overrides applied."""
    profile = dict(config_yaml.get("profile") or {})
    try:
        from backend.app.db import SessionLocal
        from backend.app.models import Setting

        db = SessionLocal()
        try:
            row = db.query(Setting).filter(Setting.key == "profile").first()
        finally:
            db.close()
    except Exception:  # noqa: BLE001
        row = None
    if row and isinstance(row.value, dict):
        profile.update(row.value)
    return profile


def build_context(
    *,
    contact_name: str | None = None,
    company: str | None = None,
    job_title: str | None = None,
    job_url: str | None = None,
    matched_keywords: list[str] | None = None,
    sender_name: str | None = None,
    portfolio_url: str | None = None,
    github_url: str | None = None,
) -> dict:
    p = _profile()
    keywords = clean_keywords(matched_keywords)
    highlights = p.get("highlights") or []
    return {
        "hr_first_name": hr_first_name(contact_name),
        "company": company or "your company",
        "job_title": job_title or "",
        "job_url": job_url or "",
        "matched_keywords": ", ".join(keywords),
        "sender_name": sender_name or p.get("name") or "",
        "sender_title": p.get("title") or "",
        "sender_phone": p.get("phone") or "",
        "sender_email": p.get("email") or "",
        "sender_location": p.get("location") or "",
        "sender_remote": p.get("remote") or "",
        "sender_years": p.get("years_experience") or "",
        "expected_ctc": p.get("expected_ctc") or "",
        "notice_period": p.get("notice_period") or "",
        "roles": p.get("roles") or "",
        "stack": p.get("stack") or "",
        "highlights": "\n".join(f"- {h}" for h in highlights),
        "target_companies": p.get("target_companies") or "",
        "portfolio_url": portfolio_url or p.get("portfolio_url") or "",
        "github_url": github_url or p.get("github_url") or "",
        "linkedin_url": p.get("linkedin_url") or "",
    }


def render(template_str: str, context: dict) -> str:
    tmpl = _env.from_string(template_str)
    return tmpl.render(**context)

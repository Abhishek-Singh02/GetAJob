import logging
import re
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
from email_validator import EmailNotValidError, validate_email

from backend.app.db import SessionLocal
from backend.app.models import Company, Contact
from backend.app.services.resolver import check_mx_record

logger = logging.getLogger(__name__)

SUFFIXES = [
    "pvt", "private", "ltd", "limited", "llp", "inc",
    "technologies", "solutions", "corporation", "corp",
]
_SUFFIX_RE = re.compile(r"\b(" + "|".join(SUFFIXES) + r")\b")

# Placeholder values some sheets use instead of a real company name. When the
# company name is one of these, the domain is the only reliable identifier.
GENERIC_COMPANY_NAMES = {"co", "company", "hr", "team", "xyz", "na", "n/a", "none", "-"}


def normalize_company_name(name: str) -> str:
    name = str(name).lower()
    name = _SUFFIX_RE.sub("", name)
    name = re.sub(r"[^\w\s]", "", name)
    return name.strip()


def company_name_from_domain(domain: str | None) -> str | None:
    """Best-effort display name from a domain, e.g. hpl.co.in -> Hpl."""
    if not domain:
        return None
    parts = [p for p in str(domain).strip().lower().split(".") if p]
    if len(parts) < 2:
        return None
    root = parts[0]
    if root in ("www", "mail", "email", "hr", "jobs", "careers", "career"):
        if len(parts) < 3:
            return None
        root = parts[1]
    if not root:
        return None
    return root.replace("-", " ").replace("_", " ").title()


def resolve_company_name(raw_company, domain: str | None) -> str:
    """Use the sheet's company name, falling back to the domain when generic."""
    candidate = str(raw_company).strip() if raw_company is not None else ""
    if candidate and candidate.lower() not in GENERIC_COMPANY_NAMES:
        return candidate
    derived = company_name_from_domain(domain)
    return derived or candidate or "Unknown"


def _syntax_domain(email: str) -> tuple[bool, str | None, str | None]:
    try:
        valid = validate_email(email, check_deliverability=False)
        return True, valid.domain, None
    except EmailNotValidError as e:
        return False, None, str(e)
    except Exception as e:  # noqa: BLE001
        return False, None, str(e)


def _resolve_domains(domains: set[str], workers: int = 16) -> dict[str, bool]:
    results: dict[str, bool] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for domain, ok in zip(domains, pool.map(check_mx_record, domains)):
            results[domain] = ok
    return results


def import_hr_sheet(file_path: str, column_mapping: dict) -> dict:
    """
    Import an HR sheet. Validates syntax synchronously and resolves MX records
    concurrently across unique domains, so a ~2.5k-row sheet finishes quickly.
    """
    df = pd.read_excel(file_path)

    company_col = column_mapping["company"]
    email_col = column_mapping["email"]
    name_col = column_mapping.get("name")
    role_col = column_mapping.get("role")
    domain_col = column_mapping.get("domain")

    # Pass 1: syntax-validate all emails and collect unique domains.
    parsed = []
    domains: set[str] = set()
    for _, row in df.iterrows():
        email = row.get(email_col)
        if email is None or (isinstance(email, float) and pd.isna(email)):
            continue
        email = str(email).strip().lower()
        if not email:
            continue
        ok, domain, err = _syntax_domain(email)
        parsed.append((row, email, ok, domain, err))
        if ok and domain:
            domains.add(domain)

    # Pass 2: resolve MX records concurrently (cached per domain).
    mx_by_domain = _resolve_domains(domains)

    # Pass 3: persist.
    db = SessionLocal()
    inserted = 0
    try:
        for row, email, ok, domain, _err in parsed:
            raw_company = row.get(company_col)
            sheet_domain = str(row.get(domain_col)).strip().lower() if domain_col else None
            if sheet_domain in ("", "nan", "none"):
                sheet_domain = None
            company_name = resolve_company_name(raw_company, sheet_domain or domain)
            normalized = normalize_company_name(company_name)

            company = (
                db.query(Company)
                .filter(Company.normalized_name == normalized)
                .first()
            )
            if not company:
                company = Company(
                    name=company_name,
                    normalized_name=normalized,
                    domain=sheet_domain or domain,
                )
                db.add(company)
                db.flush()
            elif company.domain is None and (sheet_domain or domain):
                company.domain = sheet_domain or domain

            if db.query(Contact).filter(Contact.email == email).first():
                continue

            db.add(
                Contact(
                    company_id=company.id,
                    name=row.get(name_col) if name_col else None,
                    email=email,
                    role_title=row.get(role_col) if role_col else None,
                    source="sheet",
                    email_valid=ok,
                    mx_ok=mx_by_domain.get(domain, False) if ok else False,
                )
            )
            inserted += 1
        db.commit()
        logger.info("Import completed: %d contacts.", inserted)
        return {"inserted": inserted, "rows": len(parsed), "domains": len(domains)}
    except Exception as e:  # noqa: BLE001
        logger.error("Import failed: %s", e)
        db.rollback()
        raise
    finally:
        db.close()

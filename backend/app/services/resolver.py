from functools import lru_cache

import dns.resolver
from email_validator import validate_email, EmailNotValidError
from rapidfuzz import process, fuzz

from backend.app.db import SessionLocal
from backend.app.models import Company

_resolver = dns.resolver.Resolver()
_resolver.timeout = 2.0
_resolver.lifetime = 3.0


@lru_cache(maxsize=4096)
def check_mx_record(domain: str) -> bool:
    try:
        _resolver.resolve(domain, "MX")
        return True
    except Exception:
        return False


def validate_email_address(email: str) -> tuple[bool, bool, str | None]:
    try:
        valid = validate_email(email, check_deliverability=False)
        mx_ok = check_mx_record(valid.domain)
        return True, mx_ok, None
    except EmailNotValidError as e:
        return False, False, str(e)
    except Exception as e:
        return False, False, f"Validation failed: {e}"


def match_company(name: str):
    db = SessionLocal()
    try:
        companies = db.query(Company.id, Company.name).all()
    finally:
        db.close()

    company_names = {c.name: c.id for c in companies}
    if not company_names:
        return None

    match = process.extractOne(name, company_names.keys(), scorer=fuzz.token_sort_ratio)
    if match and match[1] >= 90:
        return company_names[match[0]]
    return None

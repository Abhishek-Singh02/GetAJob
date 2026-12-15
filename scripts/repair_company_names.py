"""One-off repair: split the placeholder 'Co' company and backfill domains.

Rows whose sheet company name was the placeholder "Co" are regrouped by their
email domain so each contact sits under the right company. Domains are also
backfilled for every company from its contacts.
"""

from __future__ import annotations

import sys

from sqlalchemy import func

from backend.app.db import SessionLocal
from backend.app.models import Company, Contact
from backend.app.services.importer import (
    company_name_from_domain,
    normalize_company_name,
)


def _email_domain(email: str | None) -> str | None:
    if not email or "@" not in email:
        return None
    return email.rsplit("@", 1)[1].strip().lower() or None


def main() -> int:
    db = SessionLocal()
    try:
        placeholder = (
            db.query(Company).filter(func.lower(Company.name) == "co").first()
        )
        moved = 0
        if placeholder:
            contacts = (
                db.query(Contact).filter(Contact.company_id == placeholder.id).all()
            )
            for contact in contacts:
                domain = _email_domain(contact.email)
                derived = company_name_from_domain(domain)
                if not derived:
                    continue
                normalized = normalize_company_name(derived)
                target = (
                    db.query(Company)
                    .filter(Company.normalized_name == normalized)
                    .first()
                )
                if not target:
                    target = Company(
                        name=derived,
                        normalized_name=normalized,
                        domain=domain,
                    )
                    db.add(target)
                    db.flush()
                elif target.domain is None:
                    target.domain = domain
                contact.company_id = target.id
                moved += 1
            if moved == 0:
                db.delete(placeholder)
            db.commit()

        backfilled = 0
        for company in db.query(Company).all():
            if company.domain:
                continue
            domain = (
                db.query(Contact.email)
                .filter(Contact.company_id == company.id)
                .all()
            )
            domains = {_email_domain(e[0]) for e in domain}
            domains.discard(None)
            if domains:
                company.domain = sorted(domains)[0]
                backfilled += 1
        db.commit()

        print(f"contacts moved out of 'Co': {moved}")
        print(f"company domains backfilled: {backfilled}")
        print(f"companies now: {db.query(func.count(Company.id)).scalar()}")
        print(f"contacts now: {db.query(func.count(Contact.id)).scalar()}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())

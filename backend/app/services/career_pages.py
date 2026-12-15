"""Optional (Phase 7) career-page email finder.

Lightweight v0: fetch a company homepage/contact page over HTTP and extract
candidate email addresses. This is a stand-in for the heavier Playwright/
Crawl4AI approach described in the plan; it does not render JavaScript.
"""

from __future__ import annotations

import re

import httpx

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")

# Common paths to try beyond the root domain.
PATHS = ["", "/contact", "/contact-us", "/careers", "/about"]

# Addresses that are never useful for outreach.
_IGNORE = {
    "example@example.com",
    "noreply@",
    "no-reply@",
    "donotreply@",
    "privacy@",
    "abuse@",
}


def _looks_useful(email: str) -> bool:
    e = email.lower()
    if any(e.startswith(p) or f" {p}" in e for p in _IGNORE):
        return False
    if any(tag in e for tag in ("noreply", "no-reply", "donotreply")):
        return False
    return True


def extract_emails(html: str) -> list[str]:
    found = {m.lower() for m in _EMAIL_RE.findall(html or "")}
    return sorted(e for e in found if _looks_useful(e))


def find_emails_for_domain(domain: str, timeout: float = 8.0) -> list[str]:
    """Best-effort: fetch a few pages and union the emails found."""
    domain = domain.strip().rstrip("/")
    if not domain:
        return []
    if not domain.startswith("http"):
        domain = f"https://{domain}"

    emails: set[str] = set()
    with httpx.Client(timeout=timeout, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"}) as client:
        for path in PATHS:
            url = f"{domain}{path}"
            try:
                resp = client.get(url)
                if resp.status_code == 200 and "text/html" in resp.headers.get("content-type", ""):
                    emails.update(extract_emails(resp.text))
            except Exception:  # noqa: BLE001
                continue
    return sorted(emails)

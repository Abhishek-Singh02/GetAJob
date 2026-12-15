# Phase 7 (optional): Career-page finder

## What was built (v0)
- `backend/app/services/career_pages.py`: `extract_emails(html)` (regex,
  filters noreply/abuse/privacy) and `find_emails_for_domain(domain)` which
  fetches a handful of common paths over HTTP with `httpx` (no JS rendering).
- `POST /contacts/discover?domain=...&company_name=...`: finds emails, validates
  syntax + MX, and stores them as `source="career_page"` contacts.
- Tests in `backend/tests/test_career_pages.py` (network mocked).

## Deliberately not done
- The plan's full Playwright/Crawl4AI version (JS-rendered career pages). This
  v0 is a pragmatic stand-in; upgrade later if static fetches are insufficient.

## Verify
`pytest backend/tests/test_career_pages.py`

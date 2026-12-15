# Phase 4: Dashboard

## What was built
- REST API under `backend/app/api/`: `jobs`, `contacts`, `templates`,
  `accounts`, `emails`, `runs`, `queue`, `imports` (import), `scrape`,
  `settings`, `stats`. Wired in `backend/app/main.py` with CORS for the
  local Next.js dev server.
- API schemas in `backend/app/schemas.py` (ORM `from_attributes` outputs).
- `backend/app/services/templates.py`: Jinja2 rendering (StrictUndefined),
  variable discovery, context building; used by `/templates/{id}/preview`.
- Next.js App Router dashboard in `web/`: Jobs (filter + shortlist/ignore +
  detail drawer), Contacts, Templates (editor + live preview), Accounts, plus
  Today, Log and Settings. TanStack Query for data; Tailwind for styling.

## Files touched
- `backend/app/api/*.py`, `backend/app/schemas.py`,
  `backend/app/services/templates.py`, `backend/app/main.py`
- `backend/tests/test_api.py`
- `web/app/**`, `web/lib/api.ts`, `web/components/ui/**`, `web/*.config.*`

## How to verify
- `make test` (API tests included).
- `make api` + `make web`, open http://localhost:3000.
- Acceptance: filter jobs, shortlist/ignore, edit a template, and preview it
  against a real job + contact — all exercised by `test_api.py`
  (`test_list_and_filter_jobs`, `test_patch_job_shortlist_toggle`,
  `test_template_crud_and_preview`).

## Notes
- Dashboard pinned to Next 14.2.35; see DECISIONS.md for the audit rationale.
- `web/.env.local` (from `.env.local.example`) points the UI at the API.

# Phase 8: Companies view and dashboard

## What was built
- `backend/app/services/overview.py` + `backend/app/api/overview.py`:
  `GET /overview` aggregates everything the dashboard shows in one server-side
  pass — sent today per account, company coverage, reply/bounce rate,
  shortlisted job count, daily capacity against the ramp cap, a 14-day
  outreach pace series, the job and contact funnels, recent activity, and
  prioritised next actions.
- Next actions are derived from real conditions, each with a CTA that links to
  the page that resolves it: paused account, queue built but unsent, jobs
  awaiting scoring, no jobs scraped, shortlisted job without a contact, high
  bounce rate, reply rate, sheet campaign off, allowlist state.
- `web/app/dashboard/page.tsx` — KPI cards, Recharts pace chart, both funnels,
  capacity meters, recent activity list and the next-actions panel. Polls
  every 15 seconds.
- `web/app/dashboard/page.tsx` is the landing page; `/` redirects to it.
- `backend/app/api/companies.py` + `web/app/companies/page.tsx` — the
  Companies view: contact counts, sent/replied/bounced counts, emails today,
  last contacted date, filters for `never` / `today` / `ever`, server-side
  pagination and search.
- Company campaign state is derived at query time from `emails` joined to
  `contacts` — no extra table, so it can never drift from the real history.
- `web/components/ui/data-table.tsx` — shared TanStack Table used by Jobs,
  Contacts, Companies and Log: sortable columns, search box, row counts,
  server-side pagination.
- `scripts/repair_company_names.py` — one-off repair for the bogus `Co`
  company bucket and the domain backfill.

## Files touched
- `backend/app/services/overview.py`, `backend/app/api/overview.py`
- `backend/app/api/companies.py`, `backend/app/api/overview.py`
- `backend/app/models.py` (company contact counts)
- `backend/tests/test_overview.py`
- `web/app/dashboard/page.tsx`, `web/app/companies/page.tsx`
- `web/components/ui/data-table.tsx`, `web/lib/api.ts`

## How to verify
```bash
make test         # includes backend/tests/test_overview.py
make api && make web
open http://localhost:3000/dashboard
```

## Acceptance
- [x] One aggregated endpoint backs the whole dashboard.
- [x] The dashboard stays fast with ~1.6k companies and ~2.2k contacts.
- [x] Next actions always have a working link to the page that fixes them.
- [x] Companies view filters by campaign state and pages server-side.

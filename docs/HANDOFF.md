# Handoff
Last updated: 2026-12-16 by opencode

## Status
- Current phase: 9 (Scraper control center) — code complete and verified.
- Phases 1-8 complete. Live sending is ENABLED (`DRY_RUN=false`) but gated by
  a recipient allowlist.
- 78 backend tests passing, lint clean, Next.js build clean.
- The scraper is **ready to use**: Greenhouse/Lever/Ashby boards and generic
  career pages are read directly, the `/scraper` page drives everything, and a
  live run inserted 173 real jobs from two Greenhouse boards.

## What changed most recently
1. **Scraper control center** (`web/app/scraper/page.tsx`, nav item "Scraper").
   Stat cards (last run, sources enabled/total, jobs scraped, failed runs),
   action buttons (scrape everything / portals only / company sources /
   discover sources / build profiles / score jobs), a sources table with
   on-off toggles and a delete button, and a run-history table. Auto-refreshes
   every 5 seconds.
2. **ATS + career-page reader** (`backend/app/services/job_sources.py`).
   Greenhouse, Lever, Ashby, Workday, SmartRecruiters, Recruitee, Personio,
   Teamtailor, Workable, Jobvite, Breezy, JazzHR, plus a JSON-LD
   `JobPosting` fallback for plain career pages. No browser automation.
3. **Scraper service rewrite** (`backend/app/services/scraper.py`):
   per-source error isolation, round-robin source order (never-run first),
   `ScrapeRun` records for manual and scheduled runs, status counters, and a
   process-wide `_RUN_LOCK` so two scrapes never overlap.
4. **Scrape API** (`backend/app/api/scrape.py`): `GET /scrape/status`,
   `GET /scrape/runs`, `GET /scrape/sources`, `PATCH /scrape/sources/{id}`,
   `DELETE /scrape/sources/{id}`, `POST /scrape/sources/refresh`,
   `POST /scrape/sources/import`, `POST /scrape/run` (background, returns
   409 if a run is active), `POST /scrape/run/sync` (legacy, portal-only).
5. **New tables** (`scrape_sources`, `scrape_runs`) with migration
   `b2c7d1e4f908` (idempotent, already applied to the live DB) and
   `Job.scrape_source_id` FK so every job knows its board.
6. **`config.yaml -> scraping`** block: portals on/off, company sources on/off,
   `max_per_run: 40`, `discovery_limit: 25`, ATS provider list, career paths,
   request delay and timeout. Editable from Settings.
7. **Scheduler** now records scheduled scrapes as `ScrapeRun(trigger="scheduler")`
   and skips a tick if a scrape is already running.
8. **Dashboard** "no jobs" action item now links to `/scraper`; a
   "Scrape new jobs" quick action was added.
9. **Docs synced**: README, RUNBOOK, PROGRESS, DECISIONS, phase-8 notes.

## Next exact step
1. Commit and push the scraper work (nothing is committed yet — see Git state).
2. Run discovery across the full company sheet so the sources table reflects
   the whole imported list:
   ```bash
   curl -X POST "localhost:8000/scrape/sources/refresh?limit=200"
   ```
   (repeat or raise `scraping.company_sources.discovery_limit` until the
   sheet is covered).
3. Score the new jobs so they reach the Jobs page with a score:
   ```bash
   curl -X POST "localhost:8000/jobs/score?limit=100"
   ```

## In progress / half-done
- Nothing half-done. The whole scraper feature is implemented, tested and
  verified against the live database.

## Git state
- Branch: `main`
- Last commit: `456157e docs: document dashboard metrics, libraries and daily workflow`
- Uncommitted changes (all intentional, part of the scraper feature):
  - modified: `backend/app/api/scrape.py`, `backend/app/models.py`,
    `backend/app/services/overview.py`, `backend/app/services/scraper.py`,
    `backend/app/workers/scheduler.py`, `backend/tests/test_scraper.py`,
    `config.yaml`, `web/app/dashboard/page.tsx`, `web/app/layout.tsx`,
    `web/app/settings/page.tsx`, `web/lib/api.ts`, `README.md`,
    `docs/RUNBOOK.md`, `docs/PROGRESS.md`, `docs/DECISIONS.md`,
    `docs/HANDOFF.md`
  - new: `backend/alembic/versions/b2c7d1e4f908_add_scrape_sources_and_runs.py`,
    `backend/app/services/job_sources.py`,
    `backend/tests/test_scrape_sources.py`, `web/app/scraper/page.tsx`

## How to verify the current state
```bash
make migrate      # idempotent, safe to re-run
make test         # expect: 78 passed
make lint         # compileall + tsc --noEmit
cd web && npx next build   # expect: 14 routes
```
Live scraper smoke test (read-only against job boards):
```bash
curl "localhost:8000/scrape/status"
curl -X POST "localhost:8000/scrape/run?portals=false&sources=true&max_sources=2"
sleep 15 && curl "localhost:8000/scrape/runs?limit=1"
```

## Environment state
- `.env`: OMNIROUTE_BASE_URL/API_KEY set; both Gmail app passwords set;
  `DRY_RUN=false`.
- `config.yaml -> profile`: name, phone, email, location, portfolio, github,
  linkedin, expected_ctc "18-20 LPA", notice_period "Immediately available (0 days)".
- `config.yaml -> queue.allowed_contact_emails`: still only Abhishek's two
  own addresses. Live sends go nowhere else.
- Database `data/jobapply.db`: 228 jobs (173 from Greenhouse boards, 55 from
  Indeed/Naukri), 1646 companies, 2193 contacts, 2 scrape sources
  ("Razorpay (greenhouse)", "Figma (greenhouse)"), 2 scrape runs.
- Backups of the pre-scraper database:
  `/var/folders/9n/3lztnmss7m777f84f8ptp01h0000gp/T/opencode/jobapply.db.bak`
  (`.bak2`, `.bak3` are later copies).

## Known issues and blockers
- `Job.salary_min/salary_max` are never populated by the scraper, so the CTC
  gate in `matching` never fires.
- `tracker.fetch_messages` reads the INBOX only; Gmail's sent folder is
  `[Gmail]/Sent Mail` (a literal `"Sent"` folder does not exist on this account).
- The account B outreach path is not scoped to shortlisted companies; it walks
  the whole sheet. The allowlist is the only thing preventing broad sends -
  consider adding a `preferred_companies_only` option for account B.
- `sender.py` ramp cap counts all-time SENT rows as "sent today", so the
  daily cap can be under-counted after a restart.
- `queue.py::_campaign_config` takes an unused `company_order` argument.
- `queue.sheet_campaign.enabled: false` - account B outreach stays off until
  deliberately enabled.
- Next.js 14.2.35 has `npm audit` advisories fixed only in Next 15/16; accepted
  because the app is localhost-only (see DECISIONS.md).

## Questions waiting for Abhishek
- Confirm the CTC line ("18-20 LPA") and the notice-period wording are
  acceptable in the email body, or should they be softened / removed.
- Confirm the role split: A = Senior Frontend (`resume_a`), B = Fullstack
  (`resume_b`).
- Should the scheduled scrape stay at 08:00/18:00, or should it run more
  often now that company boards are cheap to fetch?

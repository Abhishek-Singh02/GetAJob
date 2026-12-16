# Handoff
Last updated: 2026-12-16 by opencode

## Status
- Current phase: 9 (Scraper control center) — code complete and verified.
- Phases 1-8 complete. Live sending is ENABLED (`DRY_RUN=false`) but gated by
  a recipient allowlist.
- 90 backend tests passing, lint clean, Next.js build clean.
- The scraper is **ready to use**: Greenhouse/Lever/Ashby boards and generic
  career pages are read directly, the `/scraper` page drives everything, and a
  live run inserted 173 real jobs from two Greenhouse boards.

## What changed most recently
1. **Shared HTTP client** (`backend/app/services/http_client.py`): one httpx
   client for the whole process, per-host pacing, retries with backoff, an
   in-memory body cache and conditional GETs (ETag / Last-Modified).
   Validators are captured per source and persisted in `ScrapeSource.etag`, so
   a restarted process still asks for `If-None-Match`. A 304 without a cached
   body triggers one unconditional re-fetch instead of an empty source.
2. **Schema self-healing** (`backend/app/db.py`): `schema_drift()` lists the
   columns the models expect but the database lacks; `ensure_schema()` patches
   them with `ALTER TABLE`. Called from the FastAPI lifespan and before every
   scrape run, so a stale database can no longer abort a run with
   `no such column: scrape_sources.ats_type`.
3. **Phase isolation** (`backend/app/services/scraper.py`): the portals phase
   and the company-sources phase each fail on their own; a broken phase is
   recorded in `detail.errors` and the run still completes. `found` now counts
   jobs seen (not only jobs inserted).
4. **ats-scrapers backend** (`backend/app/services/ats_backends.py`): the long
   tail of ATS platforms (Workday, SmartRecruiters, Jobvite, …) plus the
   company directory that says which board a company publishes on. The
   directory is downloaded once to `data/cache/` and reused for 24h.
5. **Single parallel JobSpy call**: one `scrape_jobs` call per profile
   replaces the old serial loop; a site that comes back empty is retried on
   its own so its error is recorded instead of looking like "no results".
6. **Migration** `c3d8f2a19b74` adds `ScrapeSource.ats_type`, `ats_slug` and
   `etag` (idempotent, applied to the live DB).
7. **Config**: `scraping.http` (timeout, per-host delay, retries, backoff),
   `scraping.source_concurrency: 8`, `scraping.ats_backend` block. The old
   global `request_delay_seconds` is gone — pacing is per host now.

## Next exact step
1. Commit the scraper work (nothing is committed yet — see Git state).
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
- Last commit: `facc1b2 feat(scraper): add ATS job sources and scraping control center`
- Uncommitted changes (all intentional, part of the scraper performance work):
  - modified: `backend/app/db.py`, `backend/app/main.py`, `backend/app/models.py`,
    `backend/app/services/job_sources.py`, `backend/app/services/scraper.py`,
    `backend/tests/test_scrape_sources.py`, `config.yaml`, `requirements.txt`,
    `README.md`, `docs/PLAN.md`, `plan.md`
  - new: `AGENTS.md`,
    `backend/alembic/versions/c3d8f2a19b74_add_scrape_source_ats_columns.py`,
    `backend/app/services/ats_backends.py`,
    `backend/app/services/http_client.py`,
    `backend/tests/test_http_client.py`

## How to verify the current state
```bash
make migrate      # idempotent, safe to re-run
make test         # expect: 90 passed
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
  (`.bak2` … `.bak5` are later copies).

## Known issues and blockers
- `Job.salary_min/salary_max` are only populated for boards that publish a
  salary, so the CTC gate in `matching` fires rarely.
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

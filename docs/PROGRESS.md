# Progress

Status legend: [ ] todo · [~] in progress · [x] done · [!] blocked

## Phase 1: Skeleton, DB, scraper
- [x] Skeleton (FastAPI, structure) - 2026-12-15
- [x] DB models & migrations - 2026-12-15
- [x] Config loading - 2026-12-15
- [x] JobSpy scraper with dedupe + per-site failure isolation - 2026-12-15

## Phase 2: Import and resolver
- [x] Sheet import with column mapping - 2026-12-15
- [x] Normalization & email/MX validation (concurrent, cached) - 2026-12-15
- [x] Fuzzy company matching - 2026-12-15
- [x] Full ~2.2k-row import in ~16s (< 60s acceptance) - 2026-12-15

## Phase 3: Matcher
- [x] Resume profile extraction (pypdf + instructor) - 2026-12-15
- [x] Keyword prefilter (no LLM below threshold) - 2026-12-15
- [x] instructor-based LLM scoring via OmniRoute - 2026-12-15
- [x] Cached / skip when already scored - 2026-12-15
- [x] Resume-choice constrained to A/B (`Literal["A","B"]`) - 2026-12-15
- [x] Both resume profiles used per job (not just the first) - 2026-12-15
- [x] Location gate (Pune / remote / Maharashtra region) - 2026-12-15
- [x] Role-family gate (frontend / backend / fullstack / senior) - 2026-12-15
- [x] Salary gate against the target CTC band - 2026-12-15
- [x] Matched-keyword cleaning (short skill names only) - 2026-12-15
- [x] Callable pipeline: `POST /jobs/profiles/build`, `POST /jobs/score` - 2026-12-15
- [x] Real run on 54 scraped jobs: 2 shortlisted, 2 scored, 50 filtered - 2026-12-15

## Phase 4: Dashboard
- [x] REST API (jobs, contacts, templates, accounts, import, scrape, settings, stats) - 2026-12-15
- [x] Next.js pages: Jobs, Contacts, Templates, Accounts - 2026-12-15
- [x] Acceptance: filter + shortlist + edit templates + live email preview - 2026-12-15
- [x] Extra pages: Today, Log, Settings - 2026-12-15
- [x] Template variables helper in the Templates page - 2026-12-15
- [x] Candidate profile block editable in Settings - 2026-12-15

## Phase 5: Queue and sender
- [x] Queue builder (caps, suppressions, company limits, account lock) - 2026-12-15
- [x] Sender: atomic claim, DRY_RUN .eml, ramp cap, delays, window, pause, stop - 2026-12-15
- [x] Queue/emails/runs API - 2026-12-15
- [x] Real self-send to Abhishek's own addresses (verified via Gmail Sent Mail: headers + both PDF attachments) - 2026-12-15
- [x] Flip DRY_RUN=false - 2026-12-15
- [x] Recipient allowlist guard (`queue.allowed_contact_emails`) after the 8-address incident - 2026-12-15
- [x] Professional email templates (role, location, CTC, notice period, portfolio/LinkedIn/GitHub) - 2026-12-15

### Incident: unintended live sends (2026-12-15)
- [x] 8 outreach emails were sent from account B to real HR contacts while running the self-send test. The queue builder pulled from the full 2191-contact sheet because the account B outreach path is not scoped to the test set.
- [x] Containment: `DRY_RUN=true` immediately, all 8 addresses added to the suppression list, test rows deleted.
- [x] Fix: `queue.allowed_contact_emails` allowlist blocks every non-listed recipient in both the application and outreach paths (2176 blocked in verification). Live sending re-enabled only after the allowlist was verified.

## Phase 6: Tracker and follow-ups
- [x] IMAP polling (imap-tools) for A and B - 2026-12-15
- [x] Bounce / reply / opt-out detection + suppressions - 2026-12-15
- [x] Follow-ups (off by default, one max, same thread) - 2026-12-15
- [x] APScheduler worker (scrape 2x/day, tracker 10 min, followups daily) - 2026-12-15

## Phase 7 (optional): Career-page finder
- [x] Lightweight httpx email finder + /contacts/discover (v0, no JS rendering) - 2026-12-15
- [ ] Full Playwright / Crawl4AI version (deferred; optional)

## Phase 8: Companies view and dashboard
- [x] Companies API (`GET /companies`, `/companies/summary`, `/companies/{id}`) with per-company campaign state - 2026-12-15
- [x] Companies dashboard page (server-paginated, searchable, contacted filters) - 2026-12-15
- [x] Day-by-day sheet campaign for account B (`queue.sheet_campaign`) - 2026-12-15
- [x] Importer resolves placeholder company names from the domain column - 2026-12-15
- [x] One-off repair of the bogus "Co" company bucket + domain backfill - 2026-12-15
- [x] Shared TanStack Table for Jobs / Contacts / Companies / Log - 2026-12-15
- [x] Dashboard page: KPIs, 14-day pace chart, funnels, capacity, recent activity, prioritised next actions - 2026-12-15
- [x] `GET /overview` aggregates everything the dashboard shows in one call - 2026-12-15

## Phase 9: Scraper control center
- [x] ATS / career-page discovery and fetching (`backend/app/services/job_sources.py`): Greenhouse, Lever, Ashby, Workday, SmartRecruiters, Recruitee, Personio, Teamtailor, Workable, Jobvite, Breezy, JazzHR + JSON-LD career pages - 2026-12-16
- [x] `scrape_sources` / `scrape_runs` tables + idempotent migration `b2c7d1e4f908` - 2026-12-16
- [x] `Job.scrape_source_id` FK so every scraped job knows its board - 2026-12-16
- [x] Scraper service rewrite: per-source error isolation, round-robin source order, run records, status counters - 2026-12-16
- [x] Scrape API: `GET /scrape/status|runs|sources`, `PATCH|DELETE /scrape/sources/{id}`, `POST /scrape/sources/refresh|import`, `POST /scrape/run` (background, 409 when busy), `POST /scrape/run/sync` - 2026-12-16
- [x] `config.yaml -> scraping` block (portals, company sources, discovery limit, ATS list, career paths, delay/timeout) - 2026-12-16
- [x] Scheduler records scheduled scrapes as `ScrapeRun(trigger="scheduler")` and skips when one is already running - 2026-12-16
- [x] Scraper dashboard page (`/scraper`): stat cards, actions, sources table with on/off + delete, run history - 2026-12-16
- [x] Frontend API helpers and types for the scraper (`web/lib/api.ts`) - 2026-12-16
- [x] Nav + Dashboard quick action + Settings `scraping` section - 2026-12-16
- [x] Tests: `backend/tests/test_scrape_sources.py` (13 tests) - 2026-12-16
- [x] Live verification: Greenhouse boards for Razorpay (24) and Figma (153) inserted 173 jobs with `scrape_source_id` set - 2026-12-16
- [x] Docs synced: README, RUNBOOK, PROGRESS, DECISIONS, phase-8/phase-9 notes - 2026-12-16
- [x] Shared HTTP client (`http_client.py`): one connection pool, per-host pacing, retries, body cache, conditional GETs (ETag / Last-Modified) - 2026-12-16
- [x] Validators captured per source and persisted in `ScrapeSource.etag`; 304 without a cached body triggers an unconditional re-fetch - 2026-12-16
- [x] Schema self-healing (`db.schema_drift` / `db.ensure_schema`): a stale database is patched on the spot instead of aborting a run - 2026-12-16
- [x] Portal and company-source phases fail independently; a broken phase is recorded and the run still completes - 2026-12-16
- [x] Single parallel JobSpy call per profile, with a per-site retry when a site comes back empty - 2026-12-16
- [x] `ats-scrapers` backend for the long tail of ATS platforms + company directory cached in `data/cache/` - 2026-12-16
- [x] Migration `c3d8f2a19b74` (`ScrapeSource.ats_type`, `ats_slug`, `etag`, idempotent) applied to the live DB - 2026-12-16
- [x] Tests: `backend/tests/test_http_client.py` (6 tests) + schema-drift and phase-isolation tests - 2026-12-16
- [ ] Playwright/Crawl4AI for JS-rendered career pages (deferred; optional)
- [ ] Extract CTC from job descriptions into `Job.salary_min/salary_max` (salary gate still inert)

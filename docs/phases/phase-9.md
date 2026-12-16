# Phase 9: Scraper control center

## What was built
- `backend/app/services/job_sources.py` — job-source discovery and fetching
  beyond classic portals.
  - `ATS_PATTERNS` / `ATS_HOST_HINTS`: Greenhouse, Lever, Ashby,
    SmartRecruiters, Workday, Jobvite, Recruitee, Personio, Teamtailor,
    Workable, JazzHR, Breezy.
  - `discover_sources(domain, company)`: probes the company's career paths,
    extracts ATS links from the HTML, and returns `{name, url, kind, provider}`.
  - `detect_provider(url)`: maps a URL to its ATS.
  - `career_page_candidates(domain)`: candidate career paths to try.
  - `fetch_career_page(url)`: JSON-LD `JobPosting` parsing with an anchor
    fallback.
  - `fetch_jobs(url, provider)`: dispatches to the right fetcher.
    `FetchError` is raised on HTTP/JSON failures so a broken board is
    reported, not silently treated as "zero jobs".
  - `board_root_url(provider, url)`: normalises posting links to the board
    root so dedupe works across boards.
- `backend/app/services/scraper.py` — rewritten around the two source kinds.
  - `scrape_source(db, source)`: fetches one board, stores jobs with
    `scrape_source_id` and a resolved `company_id`, records
    `last_status` / `last_error` / `last_inserted` / `jobs_found`.
  - `refresh_sources(db, limit)`: probes company domains and registers the
    boards it finds, refreshing existing ones instead of duplicating.
  - `import_sources(db, specs)`: adds sources from an explicit list, deduping
    by name.
  - `scrape_status(db)`, `list_runs(db)`: counters and history for the UI.
  - `create_run` / `execute_run` / `run_scrape`: run records, per-source error
    isolation, round-robin source order, `_RUN_LOCK` serialization.
- `backend/app/api/scrape.py` — rewritten:
  - `GET /scrape/status`, `GET /scrape/runs`, `GET /scrape/sources`
  - `PATCH /scrape/sources/{id}` (enabled, url, name, notes)
  - `DELETE /scrape/sources/{id}` (jobs already scraped are kept)
  - `POST /scrape/sources/refresh`, `POST /scrape/sources/import`
  - `POST /scrape/run` — background run via `asyncio.create_task` +
    `asyncio.to_thread`; returns the run record immediately; `409` if a run is
    already active.
  - `POST /scrape/run/sync` — legacy synchronous portal-only endpoint.
- `backend/app/models.py` — `ScrapeSource`, `ScrapeRun`, `ScrapeRunStatus`,
  `ScrapeSourceStatus`, `Job.scrape_source_id` (FK, indexed), indexed
  `Job.source`.
- `backend/alembic/versions/b2c7d1e4f908_add_scrape_sources_and_runs.py` —
  idempotent (inspector-guarded) because SQLite cannot add a constraint with
  `ALTER TABLE`; uses `batch_alter_table` for the FK.
- `backend/app/workers/scheduler.py` — scheduled scrapes create a
  `ScrapeRun(trigger="scheduler")`, honour `scraping.portals.enabled` /
  `scraping.company_sources.enabled` / `max_per_run`, and skip when a scrape
  is already running.
- `config.yaml` — new `scraping:` block.
- `backend/app/services/overview.py` — "no jobs" action item now points at
  `/scraper`.
- `web/app/scraper/page.tsx` — the control-center page.
- `web/lib/api.ts` — `ScrapeRun`, `ScrapeSource`, `ScrapeStatus`,
  `ScoreResponse` types and the scrape/profile/score helpers.
- `web/app/layout.tsx` — nav entry "Scraper".
- `web/app/dashboard/page.tsx` — "Scrape new jobs" quick action.
- `web/app/settings/page.tsx` — `scraping` added to the editable sections.

## Phase 9b: Scraper performance and reliability

### What was built
- `backend/app/services/http_client.py` — one shared httpx client for the whole
  process.
  - per-host pacing (`per_host_delay_seconds`) instead of a global delay
  - retries with exponential backoff on transient statuses
  - in-memory body cache plus conditional GETs (ETag / Last-Modified)
  - `capture()` records the validators seen while a source is fetched
  - `seed_validators()` re-uses validators persisted by an earlier run
  - a 304 without a cached body triggers one unconditional re-fetch
  - `timeout=None` maps to httpx's client default instead of disabling timeouts
- `backend/app/services/ats_backends.py` — `ats-scrapers` adapter.
  - `resolve(url)` maps a careers URL to `(ats_type, slug)`
  - `fetch(ats_type, slug)` returns plain dicts, so it does not depend on
    `job_sources`
  - `find_company(name)` reads the company directory, cached on disk in
    `data/cache/` for `directory_ttl_hours`
- `backend/app/services/job_sources.py` — fetch order is native reader, then
  `ats-scrapers`, then the generic career page. Workday reads through
  `ats-scrapers` first because the native endpoint returns 20 postings with no
  pagination.
- `backend/app/db.py` — `schema_drift()` lists the columns the models expect
  but the database lacks; `ensure_schema()` adds them with `ALTER TABLE`. Called
  from the FastAPI lifespan and before every run.
- `backend/app/services/scraper.py` — ETag capture/seed/persist per source,
  phase isolation between the portals and the company-sources phase, and a
  `found` count that reflects jobs seen rather than jobs inserted.
- `backend/alembic/versions/c3d8f2a19b74_add_scrape_source_ats_columns.py` —
  idempotent, adds `ScrapeSource.ats_type`, `ats_slug` and `etag`.
- `backend/tests/test_http_client.py` — timeout default, 304 handling,
  validator persistence and capture.

### Acceptance
- [x] A live run against 5 boards completes in ~1.5s with 5 sources ok.
- [x] Validators are stored per source and sent on the next request.
- [x] A stale database no longer aborts a run (`no such column` fixed).
- [x] A broken phase is recorded and the run still completes.

## Files touched
- `backend/app/services/{job_sources,scraper,overview}.py`
- `backend/app/api/scrape.py`, `backend/app/models.py`
- `backend/app/workers/scheduler.py`, `config.yaml`
- `backend/alembic/versions/b2c7d1e4f908_add_scrape_sources_and_runs.py`
- `backend/tests/{test_scrape_sources,test_scraper}.py`
- `web/app/scraper/page.tsx`, `web/app/{layout,dashboard,settings}/page.tsx`,
  `web/lib/api.ts`

## How to verify
```bash
make test         # 90 passed
make lint
cd web && npx next build
```
Manual:
```bash
make api && make web
open http://localhost:3000/scraper
```
Click "Discover new sources", then "Scrape company sources", and watch the
run history table fill in.

## Acceptance
- [x] A scrape inserts jobs from a company ATS board with `scrape_source_id`
      and `company_id` set (verified live: 173 jobs from two Greenhouse
      boards).
- [x] One failing source does not abort the run; it is recorded as a source
      error and shown on the sources table.
- [x] Runs are recorded with trigger, status, found, inserted and duration,
      for both manual and scheduled runs.
- [x] Sources can be enabled, disabled and deleted from the UI.
- [x] Only one scrape runs at a time (`409` on a concurrent request).
- [x] Discovery registers new boards without duplicating existing ones.
- [x] 13 new tests in `backend/tests/test_scrape_sources.py`.
## Deliberately not done
- Playwright / Crawl4AI for JavaScript-rendered career pages. The generic
  JSON-LD fallback covers the common case; a browser is an optional upgrade.
- Salary extraction into `Job.salary_min/salary_max` (the CTC gate stays
  inert until then).
- Persisted discovery cursors — discovery always starts from the lowest
  company id, so repeated calls re-probe the same companies until the limit
  is raised. Manual calls with a larger `limit` cover more of the sheet.

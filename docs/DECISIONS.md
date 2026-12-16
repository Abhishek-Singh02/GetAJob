# Decisions

- [2026-12-15] Initial project setup following plan.md.
- [2026-12-15] Email MX validation performs syntax + our own bounded MX lookup
  (dnspython, 2s timeout, cached per domain) instead of `email-validator`'s
  built-in deliverability check, which was slow enough to hang bulk imports.
  MX lookups across unique domains are now resolved concurrently, bringing a
  ~2.2k-row import from multi-minute down to ~16s.
- [2026-12-15] Dashboard stays on Next.js 14.2.35 (latest 14.x). `npm audit`
  flags server-side advisories fixed only in Next 15/16. This app binds to
  localhost, uses no `next/image`, no Server Actions, and no rewrites, so the
  flagged attack surfaces are not reachable. Revisit (upgrade to Next 15+) if
  the app is ever exposed beyond 127.0.0.1.
- [2026-12-15] Backend is imported as the `backend.app` package (repo root on
  PYTHONPATH) so tests and Uvicorn resolve the same module paths. The DB URL is
  configurable via `DATABASE_URL` for test isolation.
- [2026-12-15] SMTP send uses port 465 (implicit TLS) as the primary path, per
  the plan ("465 SSL or 587 STARTTLS"); 587 can be added if 465 is blocked.
- [2026-12-15] APScheduler runs inside the FastAPI process (scrape 8:00/18:00,
  inbox poll every 10 min, follow-ups daily). Guarded by `DISABLE_SCHEDULER=1`
  which the test suite sets so `TestClient` startup does not launch background
  network jobs.
- [2026-12-15] Phase 7 implemented as a lightweight httpx-based email finder
  (`services/career_pages.py`) rather than Playwright/Crawl4AI. It does not
  render JavaScript; it is a v0 that can be upgraded. Phase 7 is optional.
- [2026-12-15] DRY_RUN remains `true`. The real self-send gate and flipping to
  live sending require the user's credentials and explicit sign-off, so they
  are intentionally not done autonomously.
- [2026-12-15] Application resume/cover attachment mapping: A = Senior Frontend
  (`resume_a`/`cover_a`), B = Fullstack (`resume_b`/`cover_b`), seeded in
  `main.py` from `data/documents/`. Outreach emails default to `resume_a`.

- [2026-12-15] Live sending enabled after the Phase 5 gate passed (self-sends to
  Abhishek's own addresses verified in Gmail Sent Mail, headers plus both PDF
  attachments). `DRY_RUN=false` in `.env`.
- [2026-12-15] Recipients are constrained by `queue.allowed_contact_emails`. An
  allowlist (not a denylist) is used because the account B outreach path walks
  the entire imported contact sheet, and a denylist cannot guarantee that only
  intended recipients are contacted. The list starts with Abhishek's two own
  addresses and must be widened deliberately.
- [2026-12-15] LLM models: `LLM_MODEL_FAST=auto/minimax` and
  `LLM_MODEL_SMART=gemini/gemini-3.1-flash-lite`. `auto/minimax` was chosen
  because it is the only tested free option that reliably satisfies the strict
  `Literal["A", "B"]` resume-choice schema (3/3 correct routing). The Groq
  gpt-oss models fail tool-call validation against that schema, and
  `auto/best-free` returns 503 when the Groq fallback is reached.
- [2026-12-15] `ScoreOutput.resume_choice` is `Literal["A", "B"]` rather than a
  free string. The previous free string let the model return values like
  "Strong Match", which the queue could not map to a document.
- [2026-12-15] Matching hard gates live in `config.yaml -> matching`: target
  location (Pune, remote, and the Maharashtra region since Naukri reports
  "MH, India"), target role families, and a CTC band. Jobs failing a gate are
  marked `ignored` with a reason, before any LLM call.
- [2026-12-15] Matched keywords are filtered to short concrete skill names
  (max 8, no sentences or experience phrases) before they reach the email body,
  because the raw LLM output produced unreadable paragraphs in the templates.
- [2026-12-15] The candidate profile (name, phone, location, portfolio,
  LinkedIn, GitHub, expected CTC, notice period, stack, highlights) lives in
  `config.yaml -> profile` and is editable from the Settings page. Templates
  read it through the template context, so a profile change requires no
  template edits.
- [2026-12-15] Sheet placeholder company names (`Co`, `Company`, `HR`, ...) are
  not trusted: the importer derives the company name from the sheet's `domain`
  column (falling back to the email domain) and stores that domain on
  `Company`. Without this, 49 contacts across 49 different companies were
  bucketed under a single bogus company.
- [2026-12-15] Company campaign state is derived at query time from
  `emails` joined to `contacts` rather than stored on a new table. This keeps
  the migration surface at zero and guarantees the dashboard can never drift
  from the actual email history.
- [2026-12-15] The sheet campaign (`queue.sheet_campaign`) is off by default.
  It changes who is reachable, so enabling it is a deliberate act, not a
  default. It is independent of `DRY_RUN`, so the exact daily schedule can be
  rehearsed safely before live sending is enabled.
- [2026-12-15] The dashboard reads a single aggregated endpoint (`GET
  /overview`) rather than fanning out to a dozen list endpoints. The aggregate
  is computed server-side in one pass so the page stays fast with ~1.6k
  companies and ~2.2k contacts.
- [2026-12-15] Dashboard charts use Recharts v3 and icons use lucide-react.
  Recharts v2 is deprecated upstream and v3 is the maintained branch.
- [2026-12-15] The dashboard shows "next actions" rather than a wall of
  counters. Each action is derived from a real condition (paused account,
  bounce rate over threshold, queue built but unsent, jobs awaiting scoring,
  campaign off, allowlist active) and links to the page that resolves it.

- [2026-12-16] Job sources are split into two kinds in one pipeline: `portals`
  (Indeed/Naukri via JobSpy, unchanged) and `company_sources` (ATS boards and
  career pages). Both write into the same `jobs` table and the same dedupe
  hash, so a job found on Indeed and on the company's Greenhouse board is
  stored once.
- [2026-12-16] ATS boards are read through their public JSON endpoints with
  `httpx` instead of a browser. Greenhouse, Lever, Ashby, Workday,
  SmartRecruiters, Recruitee, Personio, Teamtailor, Workable and Breezy all
  expose a stable public API; a generic fallback reads JSON-LD `JobPosting`
  markup from any career page. This keeps discovery cheap and fast enough to
  run against every imported company. Playwright remains an optional upgrade
  for JS-rendered pages.
- [2026-12-16] Source discovery starts from the imported contact sheet's
  `domain` column rather than from a separate company list. The sheet already
  holds ~1.6k companies with domains, and the same domains are what ATS
  discovery needs, so no new data entry is required.
- [2026-12-16] A scrape is recorded as a `ScrapeRun` row and executes in the
  background. `POST /scrape/run` returns the run id immediately and the UI
  polls `GET /scrape/status`; a synchronous endpoint would block the browser
  for the length of a full run. A process-wide lock keeps two runs from
  overlapping (a second request gets `409`).
- [2026-12-16] Each source is fetched in isolation. A board that 404s or times
  out is stored as a source error and the run continues, mirroring the
  per-site isolation JobSpy already had for Indeed/Naukri. Failing loudly per
  source (rather than silently returning zero jobs) is what makes the sources
  table on the Scraper page useful.
- [2026-12-16] `Job.scrape_source_id` records which board a job came from.
  Without it there is no way to tell a bad board from a good one, and the
  `sources` table cannot be trusted as a list of working job feeds.
- [2026-12-16] Sources are disabled rather than deleted by default; the
  Scraper page offers a delete button for boards that are not job feeds at
  all. `DELETE /scrape/sources/{id}` keeps jobs already scraped from that
  source.
- [2026-12-16] The migration `b2c7d1e4f908` is written to be idempotent
  (inspector-guarded table/column/index creation) because SQLite cannot
  `ALTER TABLE ... ADD CONSTRAINT` and the API process may have already
  created the tables before Alembic ran. This makes `make migrate` safe to
  re-run at any time.
- [2026-12-16] The scheduled scrape (08:00 and 18:00) now records a
  `ScrapeRun` with `trigger="scheduler"` and honours the `scraping` config
  block, so the run history shows manual and scheduled runs side by side and
  the same configuration drives both paths.
- [2026-12-16] The Scraper page also owns "Build profiles" and "Score new
  jobs". Scoring is part of the job-hunting loop and having it on one page
  removes the two-step curl dance from the README while keeping the same API
  endpoints (`POST /jobs/profiles/build`, `POST /jobs/score`).

- [2026-12-16] One shared `httpx` client for the whole process
  (`services/http_client.py`) instead of a client per request. Measured on the
  live boards: 9 Greenhouse boards took 4.14s with a new client per fetch and
  3.17s with the shared client; `ats-scrapers` concurrent fetching did the same
  work in 1.45s. Keeping the connection pool alive is what removes the
  handshake cost.
- [2026-12-16] HTTP pacing is per host, not a global delay. The old global
  `scraping.request_delay_seconds: 1` serialised every board and cost ~30s of
  a 55s run; `boards-api.greenhouse.io` is a shared host, so it still gets
  `per_host_delay_seconds: 0.2` while other hosts run in parallel.
- [2026-12-16] Conditional GETs (ETag / Last-Modified) are used with the
  validators persisted in `ScrapeSource.etag`. The body cache lives in memory,
  so a restart would otherwise receive a 304 with nothing to parse; a 304
  without a cached body now triggers one unconditional re-fetch.
- [2026-12-16] The app patches its own schema drift (`db.ensure_schema`) and
  the migration `c3d8f2a19b74` is idempotent. A live run failed with
  `no such column: scrape_sources.ats_type` because the model had the column
  and the database did not; the column is now added on the spot at startup and
  before every run, so a forgotten `make migrate` cannot lose a run.
- [2026-12-16] The portal phase and the company-source phase fail
  independently. A phase that raises is recorded in the run's `detail.errors`
  and the run still completes, because one broken board must not discard the
  jobs the other phase already inserted.
- [2026-12-16] `ats-scrapers` is the backend for the long tail of ATS
  platforms and for the company directory, while the native readers stay first
  for the providers they cover well. The native readers are faster, understand
  the payload fully and support conditional requests; `ats-scrapers` covers
  Workday pagination and the 90+ other boards we do not write by hand.
- [2026-12-16] The ats-scrapers company directory (~20 MB CSV) is downloaded
  once to `data/cache/` and reused for `directory_ttl_hours`, instead of on
  every discovery call.
- [2026-12-16] One JobSpy call per profile. JobSpy scrapes the sites
  concurrently by itself and records per-site failures without raising, so a
  serial loop over sites only added sleeps. A site that comes back empty is
  retried on its own, which turns a silent failure into a recorded error.


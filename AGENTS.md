# AGENTS.md — GetAJob

Persistent instructions for any coding agent (OpenCode, Claude Code) working in this repo.

---

## 0. THE ONE RULE THAT MATTERS MOST: RESEARCH IS NOT DELIVERABLE WORK

The single biggest failure mode in this repo was an agent spending 30+ minutes
researching a library, its API surface, its benchmark numbers, and its upstream
repository — then writing a long report and **zero code**. The user had to say
"stop researching and start writing code" twice.

**Rules (non-negotiable):**

1. **Research has a hard budget.** At most **5 minutes / ~10 tool calls** of
   research for any one task. When the budget is spent, you MUST switch to
   implementation and write code, even if some details remain uncertain.
2. **Research only what blocks the next line of code.** Do not read a library's
   source to satisfy curiosity, to write a comparison table, or to produce a
   recommendation doc. Read source only when you need an exact function
   signature, column name, or return shape that you are about to call.
3. **The local codebase is the first reference — not the internet.** Read the
   neighbouring service, the existing test, the existing migration, the existing
   API router. Reuse what is already there.
4. **Prefer the smallest correct implementation.** A working 80-line version
   that compiles, passes tests, and can be refined later beats a 600-line
   "production-ready" version that is still being designed.
5. **Deliver working code in the same turn.** Do not end a turn with "here is my
   plan / here is what I found / next I will...". If the task is "implement X",
   the turn must end with X implemented and verified.
6. **Never substitute documentation for implementation.** Writing
   `docs/PLAN.md`, `docs/HANDOFF.md`, or a long chat summary is *not* the task
   unless the task was literally "write docs".
7. **One research question at a time.** Never open 6 parallel research fetches
   "while I'm at it". Resolve the blocking question, code it, then continue.
8. **Bounded exploration.** A repo scan is done when you can name the files you
   will edit. Do not map the entire repository before writing the first line.
9. **If you are unsure, implement the safe version and mark the assumption.**
   A short note "assumed X, easy to change" is worth more than another 15
   minutes of verification.
10. **Resume rule.** If a previous turn ended in research with no code, the very
    next action is an edit/write. Do not re-open the research.

**Anti-patterns to refuse:**

- "Let me first check how X works…" (more than once) → then 20 minutes pass.
- Fetching GitHub READMEs, benchmark posts, blog posts about a library.
- Installing a package, reading its whole source tree, and mapping its class
  hierarchy before writing the adapter.
- Delegating exploration to subagents and then waiting on the report.
- Producing a comparison table of three libraries instead of picking one and
  integrating it.
- Re-reading files you already read in this session.

**Budgets:**

| Situation | Budget |
|---|---|
| Task fully understood | 0 research calls — code now |
| One unknown (API shape, config key) | 1–3 calls |
| Genuinely unfamiliar library | max 10 calls, then implement with best guess |
| "Research and recommend" task | max 15 calls, answer in one short reply |

---

## 1. Project

Local job-application automation. FastAPI + SQLAlchemy 2.x + SQLite (WAL) +
APScheduler backend, Next.js 14 (App Router) dashboard. Scrapes jobs from job
portals (JobSpy) and company ATS boards, matches them against resume profiles
via an LLM, and sends role-specific application emails with an allowlist and
per-account caps.

Everything binds to `127.0.0.1`. It sends **real email**.

### Layout

```
backend/app/       FastAPI app, models, services, api routers, workers
  services/        business logic (scraper, job_sources, matcher, queue, sender, llm, importer…)
  api/             FastAPI routers
  models.py        SQLAlchemy models
  db.py            engine, SessionLocal, Base
backend/alembic/   migrations (one idempotent revision per change)
backend/tests/     pytest suite
web/               Next.js dashboard (app/, components/, lib/)
scripts/           one-off maintenance scripts
docs/              PLAN, HANDOFF, PROGRESS, DECISIONS, RUNBOOK, phases/
config.yaml        single source of truth for runtime configuration
data/              sqlite db, documents, imports, outbox (gitignored)
```

---

## 2. Commands

```bash
# Python is 3.14 in .venv — always use the venv interpreter.
export PYTHONPATH=$(pwd)

make test          # pytest backend/tests -q
make lint          # python compileall backend/app + cd web && npx tsc --noEmit
make migrate       # alembic upgrade head
make api           # uvicorn backend.app.main:app --reload --port 8000
make web           # next dev
cd web && npx next build    # full frontend build (run when web/ changed)
```

- Tests use an isolated temp SQLite DB (`backend/tests/conftest.py`) and
  `DISABLE_SCHEDULER=1`. Never point tests at `data/jobapply.db`.
- `npm install` fails with EACCES/ERESOLVE in this environment. Use
  `npm install --cache /var/folders/9n/3lztnmss7m777f84f8ptp01h0000gp/T/opencode/npm-cache <pkg>`.
- Frontend visual check: headless Chrome
  `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome --headless --dump-dom --virtual-time-budget=12000 <url>`.

---

## 3. Architecture map

| Concern | Where |
|---|---|
| DB session / engine | `backend/app/db.py` |
| Models | `backend/app/models.py` |
| Config loading | `backend/app/config.py` → `config.yaml` |
| Scrape orchestration | `backend/app/services/scraper.py` |
| ATS / career-page reading | `backend/app/services/job_sources.py` |
| Portal scraping (JobSpy) | `backend/app/services/scraper.py` → `jobspy.scrape_jobs` |
| Source discovery | `backend/app/services/job_sources.py:discover_sources` |
| Scrape REST API | `backend/app/api/scrape.py` |
| Job scoring / matching | `backend/app/services/matcher.py` |
| Outbound email | `backend/app/services/queue.py`, `sender.py` |
| Scheduled scrapes | `backend/app/workers/scheduler.py` |
| Frontend scraper page | `web/app/scraper/page.tsx` |

Data flow: `config.yaml` → `scraper.run_scrape` → `scrape_and_store`
(portals) + `scrape_source` (ATS boards) → `Job` rows → `matcher.process_job`
→ `queue.build_queue` → `sender`.

---

## 4. Code conventions

- Python: 4-space indent, type hints on public functions, `from __future__ import
  annotations` in modules that need it, `logger = logging.getLogger(__name__)`.
- Follow the style of the file you are editing. Read it first — every time.
- **Do not add comments** unless explicitly asked. Docstrings that state *why*
  are fine; inline narration of *what* the code does is not.
- Errors: service functions raise a domain error (`FetchError`, `ScraperError`);
  API layers convert to `HTTPException`; scheduler/worker paths catch broadly and
  record the error instead of crashing the run.
- One failed source never aborts a run. Each source's outcome is recorded.
- Alembic migrations are **idempotent**: inspect existing tables/columns with
  `sa.inspect(op.get_bind())` before adding anything.
- Never commit `.env`, `data/`, `web/.env.local`, or secrets.
- Conventional commits (`feat:`, `fix:`, `perf:`, `docs:`, `test:`).

---

## 5. Safety rules (email + live DB)

1. **Never clear `config.yaml → queue.allowed_contact_emails`.** It ships with
   the user's own two addresses so a live run sends to nobody else. To widen it:
   set `DRY_RUN=true` first, build a queue preview, read it, then widen.
2. `.env` currently has `DRY_RUN=false`. Treat any code path that can send mail
   as live.
3. Do not call queue-build / run / send endpoints against the live DB without
   the user asking for it in that message.
4. Back up the live DB before a destructive data change:
   `cp data/jobapply.db /var/folders/9n/3lztnmss7m777f84f8ptp01h0000gp/T/opencode/jobapply.db.bak`
5. Never commit or push unless explicitly asked.

---

## 6. Verification checklist

Before declaring a task done:

- [ ] `make test` passes (all existing tests still green)
- [ ] `make lint` passes
- [ ] `cd web && npx next build` passes **if** `web/` changed
- [ ] New behaviour has a test in `backend/tests/`
- [ ] Any new DB column has an idempotent Alembic revision
- [ ] No secrets, no `.env`, no `data/` in the diff
- [ ] `git status` shows only intended files

If a check cannot be run, say so explicitly rather than claiming it passed.

---

## 7. Definition of done

A task is done when the code exists, the tests pass, and the user can see the
result. Report the outcome in **under 4 lines**:

- what changed (file paths + behaviour),
- what was verified (exact commands),
- anything left out or assumed.

Do not pad the report with a restatement of the plan, a tutorial, or a
recap of the research.

---

## 8. Current focus (see `docs/HANDOFF.md` for full state)

- Scraper performance work is landed: shared HTTP client with per-host throttle,
  retries and ETag conditional GETs, `ats-scrapers` as an ATS backend with
  company-directory discovery, single parallel JobSpy call, batch inserts.
- The schema self-heals: `db.schema_drift()` + `db.ensure_schema()` add missing
  columns on the spot, so a stale database cannot abort a run. Keep both the
  idempotent migration and the runtime guard in sync when a column changes.
- Generic career-page fallback stays: `ats-scrapers` cannot resolve
  custom-domain career sites.
- `Job.salary_min` / `salary_max` must actually be populated or the CTC gate in
  `matcher.salary_matches` is inert.
- `ScrapeSource` has `ats_type`, `ats_slug` and `etag` columns (migration
  `c3d8f2a19b74` on top of `b2c7d1e4f908`).

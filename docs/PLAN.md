# GetAJob: Local Job Application Automation: Build Plan

Prepared for Abhishek Singh. Hand this file to Claude or opencode on desktop and build phase by phase. Every phase has acceptance criteria; do not start a phase until the previous one passes.

## 1. Goal

A local app that (a) scrapes jobs matching two resume profiles, (b) scores and aggregates them on a dashboard, (c) sends application emails from two Gmail accounts using role-based templates with the right resume and cover letter attached, and (d) also runs a slower outreach campaign to a sheet of about 2.5k companies with HR contacts. Sending is fully automatic after one manual "Start today's run" press, with hard caps, a Stop button and automatic pause rules.

Non-goals: auto-filling job-site forms, LinkedIn Easy Apply automation, cloud hosting, multi-user support.

## 2. Locked decisions

| Area | Choice |
| --- | --- |
| Backend | Python 3.11+, FastAPI, SQLAlchemy 2.x, Alembic, SQLite (WAL mode) |
| Scraping | `python-jobspy` (speedyapply/jobspy) as a library. Primary sources: Indeed and Naukri. LinkedIn optional, off by default, low volume |
| Browser | None in v1. Later, optional Playwright (or Crawl4AI on top of it) only for company career pages and finding missing HR emails |
| LLM | OmniRoute through its OpenAI-compatible endpoint, using the `openai` SDK with a custom `base_url`. `instructor` plus Pydantic for structured JSON output |
| Scheduling | APScheduler inside the FastAPI process |
| Email send | `aiosmtplib` to Gmail SMTP with app passwords (two accounts) |
| Email track | `imap-tools` to Gmail IMAP, polled every 10 minutes |
| Templates | Jinja2 |
| Matching helpers | `rapidfuzz` (company names), `email-validator` plus `dnspython` (syntax and MX) |
| PDF text | `pypdf` (read resumes once to build profiles) |
| Dashboard | Next.js (App Router), TypeScript, Tailwind, shadcn/ui, TanStack Query |
| Config | `.env` for secrets, `config.yaml` for behavior |
| Tests | pytest, httpx test client |

No vector database. Scoring is a keyword prefilter plus one LLM call per surviving job.

## 3. Architecture

```
            APScheduler (in FastAPI process)
                    |
  +-----------------+------------------+
  |                 |                  |
 Scrape job     Match job        IMAP tracker
 (JobSpy)    (prefilter + LLM)   (bounces, replies)
  |                 |                  |
  +--------> SQLite <------------------+
                |   ^
   REST API  <--+   +--- Sender worker (asyncio task)
      |                   |  picks queued emails, one at a time
 Next.js dashboard        |  caps, delays, pause rules
                          v
                 Gmail SMTP (account A, account B)
```

Everything binds to `127.0.0.1`. For phone access later, use Tailscale rather than exposing a port.

## 4. Repository layout

```
jobapply/
  backend/
    app/
      main.py            # FastAPI app, lifespan starts scheduler
      config.py          # loads .env and config.yaml
      db.py              # engine, session, WAL pragma
      models.py          # SQLAlchemy models
      schemas.py         # Pydantic models (API and LLM output)
      api/
        jobs.py          # list, patch, profiles/build, score
        contacts.py      # list, discover
        companies.py     # list, summary
        overview.py      # dashboard aggregate
        queue.py         # build today's queue
        runs.py          # start, stop, current
        accounts.py      # pause/resume, caps
        templates.py     # CRUD, preview
        settings.py      # config overrides
        imports.py       # HR sheet import
        scrape.py        # status, runs, sources, run
        stats.py         # sent/replied/bounced
        tracker.py       # poll, followups
      services/
        scraper.py       # JobSpy wrapper + ATS/career-page orchestration
        job_sources.py   # ATS detection, discovery and per-provider fetchers
        matcher.py       # prefilter and LLM scoring
        resolver.py      # company to contact matching
        importer.py      # CSV/XLSX import of HR sheet
        templates.py     # Jinja2 rendering, template selection
        queue.py         # builds daily queue, assigns accounts
        sender.py        # send loop, caps, pause rules
        tracker.py       # IMAP polling
        llm.py           # OmniRoute client plus instructor
      workers/scheduler.py
    alembic/
    tests/
  web/                   # Next.js dashboard
  data/
    jobapply.db
    documents/           # resume_a.pdf, resume_b.pdf, cover_a.pdf, cover_b.pdf
    imports/             # HR sheet
    outbox/              # .eml files in dry-run mode
  config.yaml
  .env.example
  README.md
```

## 5. Configuration

`.env` (never commit; add to `.gitignore`):

```
OMNIROUTE_BASE_URL=http://localhost:20128/v1
OMNIROUTE_API_KEY=...
LLM_MODEL_FAST=...      # prefilter-passing scoring, cheap model
LLM_MODEL_SMART=...     # optional personalization line
GMAIL_A_ADDRESS=...
GMAIL_A_APP_PASSWORD=...
GMAIL_B_ADDRESS=...
GMAIL_B_APP_PASSWORD=...
DRY_RUN=true            # true until phase 5 acceptance passes
```

`config.yaml` (all values editable from the dashboard Settings page later):

```yaml
search_profiles:
  - name: frontend-fullstack
    terms: ["react developer", "next.js developer", "full stack developer", "frontend engineer"]
    locations: ["Pune", "Remote India", "Bengaluru"]
    sites: [indeed, naukri]
    hours_old: 72
    results_wanted: 50
    country_indeed: India
linkedin:
  enabled: false
  results_wanted: 20
scraping:
  portals:
    enabled: true
  company_sources:
    enabled: true
    max_per_run: 40
    discovery_limit: 25
  ats_providers: [greenhouse, lever, ashby, smartrecruiters, workday, recruitee, personio, teamtailor, workable, jazzhr, breezy]
  career_paths: [/careers, /careers/jobs, /jobs, /join-us, /open-positions, /vacancies]
  timeout_seconds: 12
  source_concurrency: 8
  http:
    timeout_seconds: 12
    per_host_delay_seconds: 0.2
    max_retries: 2
    backoff_seconds: 0.5
  ats_backend:
    enabled: true
    directory_enabled: true
    directory_ttl_hours: 24
matching:
  prefilter_min_keyword_hits: 2
  min_score_to_queue: 70
sending:
  timezone: Asia/Kolkata
  window: "10:00-17:30"
  days: [mon, tue, wed, thu, fri]
  delay_seconds: [120, 300]
  bounce_pause_threshold: 0.05
  bounce_window: 20
  followup_after_days: 6
  followups_enabled: false
accounts:
  A:
    role: targeted        # scraped-job applications
    ramp: {days_1_3: 10, days_4_7: 20, week_2: 30, week_3_plus: 40}
  B:
    role: bulk            # HR sheet outreach
    ramp: {days_1_3: 8, days_4_7: 12, week_2: 18, week_3: 25, week_4_plus: 30}
```

Note on JobSpy: on Indeed, only one of `hours_old`, (`job_type` plus `is_remote`) or `easy_apply` can be used per search. Use `hours_old` and filter remote or job type locally after scraping.

## 6. Data model

All tables have `id`, `created_at`, `updated_at`.

| Table | Key columns |
| --- | --- |
| `jobs` | `source`, `scrape_source_id` (nullable FK to `scrape_sources`), `job_url` (UNIQUE), `dedupe_hash` (UNIQUE: normalized title+company+location), `title`, `company_name`, `company_id` (nullable FK), `location`, `is_remote`, `description`, `date_posted`, `salary_min/max`, `emails_found`, `keyword_hits`, `score`, `score_reason`, `matched_keywords` (JSON), `role_family`, `resume_choice` (A/B), `status` (new, scored, shortlisted, queued, applied, replied, rejected, ignored) |
| `companies` | `name`, `normalized_name` (UNIQUE), `domain`, `notes` |
| `contacts` | `company_id`, `name`, `email` (UNIQUE, lowercase), `role_title`, `email_valid`, `mx_ok`, `is_role_address`, `validated_at`, `source` (sheet, job\_post, manual), `assigned_account` (A/B, set at first send, never changed), `status` (new, queued, sent, replied, bounced, suppressed) |
| `accounts` | `label` (A/B), `address`, `role`, `sent_total`, `started_on`, `paused` (bool), `paused_reason`, `daily_cap_override` |
| `documents` | `label` (resume\_a, resume\_b, cover\_a, cover\_b), `path`, `profile_json` (skills, titles, years, domains), `role_families` |
| `templates` | `name`, `role_family`, `kind` (application, outreach, followup), `subject`, `body_text`, `body_html` (optional), `active` |
| `emails` | `contact_id`, `job_id` (nullable), `account_label`, `template_id`, `resume_doc_id`, `cover_doc_id`, `subject`, `body`, `message_id`, `thread_key`, `status` (queued, sending, sent, failed, bounced, replied, skipped), `error`, `scheduled_for`, `sent_at`, `kind`; UNIQUE (`contact_id`, `kind`) |
| `runs` | `started_at`, `ended_at`, `status` (running, stopping, stopped, completed, paused), `sent_count`, `failed_count`, `pause_reason` |
| `suppressions` | `email`, `reason` (unsubscribe, bounce, manual) |
| `settings` | key/value overrides of `config.yaml` |
| `scrape_sources` | `kind` (portal/ats/career_page), `provider`, `name` (UNIQUE), `url`, `company_id`, `enabled`, `status`, `last_run_at`, `last_status`, `last_error`, `last_inserted`, `total_inserted`, `jobs_found` |
| `scrape_runs` | `started_at`, `ended_at`, `status` (running/completed/failed), `trigger` (manual/scheduler), `inserted`, `found`, `sources_ok`, `sources_failed`, `duration_seconds`, `detail` (JSON), `error` |

The UNIQUE (`contact_id`, `kind`) constraint is what makes double-sending impossible, even after a crash.

## 7. Components

### 7.1 Scraper (`services/scraper.py`, `services/job_sources.py`)

Two kinds of source feed the same `jobs` table and the same dedupe hash.

**Portals (JobSpy):**
- For each search profile, term and location, call JobSpy `scrape_jobs` with the configured sites. Wrap each site call in try/except so one site failing never stops the run.
- Normalize columns to the `jobs` schema. Compute `dedupe_hash`. Insert with `ON CONFLICT DO NOTHING` on `job_url` and `dedupe_hash`.
- Sleep a random 3-8 seconds between searches. Cap total results per run.
- LinkedIn only if `linkedin.enabled` is true, with a small result cap, because it throttles quickly and its terms discourage scraping.
- Runs on a schedule (default twice a day) and via a "Scrape now" button.

**Company sources (ATS boards and career pages):**
- Discovery starts from the imported contact sheet's `domain` column: probe
  common career paths, extract ATS links from the HTML, and register each
  board found as a `scrape_source` linked to its company.
- Fetchers read each ATS's public JSON endpoint (Greenhouse, Lever, Ashby,
  Workday, SmartRecruiters, Recruitee, Personio, Teamtailor, Workable,
  Jobvite, Breezy, JazzHR). Generic career pages are read from JSON-LD
  `JobPosting` markup, with an anchor fallback.
- Every source is fetched in isolation: a board that 404s or times out is
  recorded as a source error and the run continues.
- Sources are fetched in round-robin order (never-run first, then least
  recently run), capped by `scraping.company_sources.max_per_run`.
- Each stored job carries `scrape_source_id` so a bad board can be identified
  and disabled.
- A process-wide lock keeps two scrapes from overlapping.

### 7.2 Matcher (`services/matcher.py`)

1. **Profiles (once):** extract text from each resume PDF with `pypdf`, then ask the LLM to produce a profile JSON (skills, titles, years, domains, role families). Store in `documents.profile_json`. Abhishek can edit it in the dashboard.
2. **Prefilter (free):** count keyword hits between the job title and description and each profile's skills. Jobs below `prefilter_min_keyword_hits` are marked `ignored` with no LLM call.
3. **LLM scoring:** one call per surviving job through `instructor` with this Pydantic schema: `score` (0-100), `reason` (one sentence), `matched_keywords` (list), `role_family` (enum from the configured families), `resume_choice` (A or B), `red_flags` (list: seniority mismatch, location, stack mismatch).
4. Cache by job id. Never rescore unless the description changed.
5. Jobs with `score >= min_score_to_queue` become `shortlisted`. Abhishek can also shortlist or ignore manually.

### 7.3 Contact resolver (`services/resolver.py`, `services/importer.py`)

- Import the HR sheet (CSV or XLSX) through a column-mapping step (company, HR name, email, optional role and city).
- Normalize company names: lowercase, strip punctuation and suffixes (pvt, private, ltd, limited, llp, inc, technologies, solutions).
- Validate each email: syntax (`email-validator`), MX lookup (`dnspython`, cached per domain), flag role addresses. Invalid ones are stored but marked unusable.
- Dedupe on email. Check against `suppressions`.
- Match scraped job companies to sheet companies with `rapidfuzz` (threshold 90 for auto-match, 80-90 shown for manual confirm). A match attaches that HR contact to the job.

### 7.4 Templates (`services/templates.py`)

- Role-family templates for `application` (a specific job), `outreach` (cold, no job) and `followup`.
- Variables: `{{ hr_first_name }}`, `{{ company }}`, `{{ job_title }}`, `{{ job_url }}`, `{{ matched_keywords }}`, `{{ sender_name }}`, `{{ portfolio_url }}`, `{{ github_url }}`.
- Optional one-sentence personalization via the smart model. Rules: only use facts from the resume profile or the job description, never invent anything, and the result is visible in the preview and editable before sending.
- Every outreach email ends with a one-line opt-out ("If this isn't relevant, reply 'no' and I won't write again.").
- Plain-text body first. Keep emails under 150 words.

### 7.5 Queue builder (`services/queue.py`)

Run when "Start today's run" is pressed:

1. Compute each account's remaining cap today from the ramp schedule minus emails already sent today.
2. Fill account A with `shortlisted` jobs that have a contact, highest score first.
3. Fill account B with unsent sheet contacts. Prefer companies matching search profiles, then others.
4. A contact is assigned to the first account that picks it and is locked to it afterward, including follow-ups.
5. At most one email per company per day, and at most two contacts per company in total.
6. Skip suppressed, invalid, bounced or already-emailed contacts.
7. Render subject and body, attach the correct resume and cover letter (from `resume_choice` for jobs, or from the contact's role family for outreach), and insert `emails` rows as `queued`.

The dashboard shows the queue as a preview with per-row untick and edit before the run proceeds. If automatic mode is on, it proceeds immediately after the build.

### 7.6 Sender (`services/sender.py`)

- A single asyncio task. Loop: check run is `running`, check the time window, claim the next queued email with an atomic `UPDATE ... WHERE status='queued'` setting `sending`, send, and record the result.
- Build the message with `email.message.EmailMessage`: From, To, Reply-To (the address Abhishek actually reads), Subject, a generated Message-ID, plain-text and optional HTML parts, and two PDF attachments.
- SMTP: `smtp.gmail.com` port 465 SSL or 587 STARTTLS with the app password.
- Random delay of 120-300 seconds between sends, shared across accounts so two emails never go out within seconds of each other.
- On success: `sent`, store `message_id`. On a temporary error: retry once after 10 minutes. On a permanent recipient error: `bounced` plus suppression.
- **Pause rules (per account):** pause the account and record the reason if there is an authentication error, a rate-limit or policy error from Gmail, or the bounce rate exceeds the threshold over the last N sends. The other account continues.
- **Stop button:** sets `runs.status='stopping'`; the loop checks it before every send.
- **DRY\_RUN=true:** writes `.eml` files to `data/outbox/` instead of sending. Stays on until phase 5 passes.

### 7.7 Tracker (`services/tracker.py`)

- Poll each account's IMAP every 10 minutes (`imap-tools`).
- **Bounces:** messages from `mailer-daemon` or `postmaster`; parse the failed recipient, mark the email `bounced`, the contact `bounced`, and add a suppression.
- **Replies:** match `In-Reply-To` or `References` to stored `message_id`; mark `replied`, update the job to `replied`, and stop any follow-up.
- **Opt-outs:** replies that are a plain "no", "unsubscribe" or "stop" add a suppression.
- Only read headers and the first part of the body. Do not store the full inbox.

### 7.8 Follow-ups (phase 6, off by default)

One follow-up after `followup_after_days` days with no reply, from the same account, as a reply in the same thread (set `In-Reply-To` and `References`). Never more than one.

## 8. Sending safety rules (non-negotiable)

- Respect the per-account ramp. Never exceed cap regardless of what the UI requests.
- No duplicate sends: UNIQUE constraint plus atomic claim.
- Send only inside the time window on configured days.
- Honor suppressions and opt-outs always.
- No fabricated claims in any email. Personalization uses resume facts only.
- Credentials live only in `.env`; never log them or any email body at INFO level.

## 9. API (FastAPI)

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/jobs` | Filter by status, score, source, company, date |
| PATCH | `/jobs/{id}` | Shortlist, ignore, change resume choice |
| POST | `/jobs/profiles/build` | Extract resume profiles from the PDFs |
| POST | `/jobs/score` | Score pending jobs against the profiles |
| POST | `/scrape/run` | Trigger a scrape (background; `portals` / `sources` / `max_sources` query params) |
| GET | `/scrape/status` | Scraper counters and active run |
| GET | `/scrape/runs` | Scrape run history |
| GET | `/scrape/sources` | List job boards and career pages |
| PATCH | `/scrape/sources/{id}` | Enable, disable, rename or edit a source |
| DELETE | `/scrape/sources/{id}` | Remove a source (already-scraped jobs are kept) |
| POST | `/scrape/sources/refresh` | Discover ATS boards from imported company domains |
| POST | `/scrape/sources/import` | Register sources from an explicit list |
| POST | `/import/contacts` | Upload and map HR sheet |
| GET | `/contacts` | List with status filters |
| POST | `/queue/build` | Build today's queue (returns preview) |
| PATCH | `/emails/{id}` | Edit subject or body, skip |
| POST | `/runs/start` | Start sending |
| POST | `/runs/stop` | Stop sending |
| GET | `/runs/current` | Live status, counts, next send time |
| GET/PATCH | `/accounts` | Caps, pause or resume |
| GET/POST/PATCH | `/templates` | Manage templates, preview render |
| GET/PATCH | `/settings` | Config overrides |
| GET | `/stats` | Sent, replied, bounced, per day |
| GET | `/overview` | Dashboard aggregate (KPIs, funnels, actions) |

## 10. Dashboard pages

1. **Dashboard:** one aggregated screen — KPIs, 14-day pace chart, funnels,
   capacity per account, recent activity, prioritised next actions with CTAs.
2. **Scraper:** the job-hunting control center — trigger scrapes, discover new
   ATS boards, build resume profiles, score new jobs, enable/disable/delete
   sources, read run history.
3. **Jobs:** table with score, reason, company, source, status, quick actions, and a detail drawer (description, matched keywords, attached contact).
4. **Today:** queue preview, big "Start today's run" and "Stop" buttons, live progress, per-account cap meters.
5. **Contacts:** imported sheet with validity, status and assigned account.
6. **Templates:** editor with live preview and variable list.
7. **Accounts:** both Gmail accounts, caps, pause state and reason, last IMAP check.
8. **Log:** every email with status and errors, plus replies and bounces.
9. **Settings:** search profiles, caps, window, delays, scraping options.
10. **Companies:** imported sheet with per-company campaign state.

## 11. Build phases and acceptance criteria

**Phase 1: Skeleton, DB, scraper.** Repo, FastAPI, SQLAlchemy models, Alembic migration, config loading, JobSpy scrape with dedupe. Acceptance: a scrape run inserts jobs from Indeed and Naukri; running it twice adds zero duplicates; one site failing does not abort the run.

**Phase 2: Import and resolver.** Sheet import with column mapping, normalization, email validation, MX cache, company matching. Acceptance: the 2.5k-row sheet imports in under a minute; invalid and duplicate emails are flagged; a test job from a known company attaches the right contact.

**Phase 3: Matcher.** Resume profiles, prefilter, instructor-based scoring through OmniRoute, caching. Acceptance: 50 jobs scored with valid structured output; below-threshold jobs make no LLM call; rescoring is skipped for unchanged jobs.

**Phase 4: Dashboard.** Jobs, Contacts, Templates, Accounts pages wired to the API. Acceptance: filter, shortlist and edit templates from the UI; preview renders a real email for any job and contact.

**Phase 5: Queue and sender (DRY\_RUN first).** Queue builder, sender with caps, delays, windows, pause rules, Stop button. Acceptance (all with DRY\_RUN=true): caps are never exceeded; killing and restarting the app mid-run never produces a duplicate `.eml`; Stop halts within one send cycle; a simulated bounce streak pauses only that account. Then send 3 real emails to Abhishek's own addresses and verify attachments and headers, and only then set DRY\_RUN=false.

**Phase 6: Tracker and follow-ups.** IMAP polling for bounces, replies and opt-outs; optional follow-ups. Acceptance: a test bounce and a test reply are detected and update statuses; suppressions are honored by the queue builder.

**Phase 7 (optional): Career-page finder.** Playwright or Crawl4AI to find HR emails or application pages for companies with no contact.

**Phase 8: Companies view and dashboard.** `GET /companies` + a Companies
page, and a Dashboard page fed by one aggregated `GET /overview` endpoint
(KPIs, 14-day pace chart, funnels, capacity, recent activity, prioritised next
actions with CTAs).

**Phase 9: Scraper control center.** Go beyond Indeed/Naukri: read company ATS
boards (Greenhouse, Lever, Ashby, Workday, SmartRecruiters, Recruitee,
Personio, Teamtailor, Workable, Jobvite, Breezy, JazzHR) and generic career
pages through their public JSON endpoints or JSON-LD markup. Acceptance: a
`/scraper` page triggers scrapes (portals and/or company sources), discovers
new boards from the imported sheet's domains, shows per-source status and run
history, and scraped jobs carry their `scrape_source_id`. One failing board
must not abort a run, and two scrapes must never overlap.

## 12. Testing

- Unit: dedupe hash, company normalization, ramp calculation, window check, template rendering, UNIQUE enforcement.
- Integration: full dry-run day with a fake SMTP server (`aiosmtpd`) and a fake IMAP source.
- Manual: three real self-sends before enabling live mode.

## 13. Risks and mitigations

| Risk | Mitigation |
| --- | --- |
| Gmail flags or throttles an account | Low ramped caps, delays, personalization, opt-out line, auto-pause, per-account isolation |
| Cold emails look like spam | Short plain-text, relevant role family, real personalization, no tracking pixels, no link-heavy body |
| Job sites block scraping | Indeed and Naukri first, small result caps, random sleeps, optional proxies, LinkedIn off by default |
| Bad LLM output | Structured output with validation, fallback to prefilter score, preview before send |
| Wrong resume sent | Resume choice shown in the queue preview and editable per email |
| Stale or wrong HR emails | MX check, bounce handling, suppression list |

## 14. Inputs needed from Abhishek before Phase 1 ends

1. The HR sheet's column headers (company, name, email, anything else).
2. Target roles, seniority and locations, plus whether remote jobs are in scope.
3. Which role family each of the two resumes targets (for example, A = frontend and React, B = full stack and Node.js).
4. The two resume PDFs and two cover letter PDFs in `data/documents/`.
5. Gmail app passwords for both accounts and the address that should receive replies.
6. Base wording for the templates, or let the builder draft them for review.

## 15. Instructions for the building agent

- Build strictly in the phase order above and stop at each acceptance gate.
- Keep `DRY_RUN=true` until Phase 5 acceptance passes.
- Never commit `.env` or anything in `data/`.
- Write tests alongside each phase. Keep functions small and typed.
- **Every new backend API must have a matching UI surface** (CTA, status badge/indicator, and success/error feedback) on the page that owns the domain — e.g. `POST /contacts/recover-bounced` gets a "Recover bounced emails" button + recovered count on `web/app/contacts/page.tsx`. Do not ship API-only features.
- Ask before changing any locked decision in section 2.
- Start with: "Implement Phase 1 from the plan."

## 16. Handoff protocol (mandatory, overrides section 15 where they differ)

The build will move back and forth between Claude and opencode whenever either hits a usage or context limit. Assume the next agent has no memory of this conversation or of the previous session. Everything it needs must be in the repo.

### 16.1 Docs to create in Phase 1 and maintain forever

All live in `docs/` and are committed to git.

| File | Purpose | Update rule |
| --- | --- | --- |
| `docs/PLAN.md` | A copy of this plan, so both agents read the same version | Changed only when Abhishek approves a plan change |
| `docs/HANDOFF.md` | The single source of truth for where work stands right now | Rewritten completely before every commit that ends a work session, and immediately when a limit looks close |
| `docs/PROGRESS.md` | Checklist of every phase and component with status (todo, in progress, done, blocked) and date | Updated whenever a status changes |
| `docs/DECISIONS.md` | Append-only log of anything that deviates from the plan or any choice the plan left open, with the reason | Append a dated entry at the time of the decision |
| `docs/RUNBOOK.md` | How to install, configure, run, test and reset the app, with exact commands | Updated whenever setup or commands change |
| `docs/phases/phase-N.md` | Per-phase notes: what was built, files touched, how to verify, known issues, what was deliberately left out | Written when the phase is finished |

Also create a `Makefile` (or `scripts/`) with `make dev`, `make test`, `make lint` and `make reset-db`, so both agents verify the project the same way.

### 16.2 `docs/HANDOFF.md` template

Keep it short and concrete. Use exact file paths and commands, never "as discussed".

```
# Handoff
Last updated: <date, time> by <Claude | opencode>

## Status
- Current phase: <N, name>
- Phase state: <not started | in progress | blocked | done>
- Last completed step: <one line>

## Next exact step
<The very next thing to do, specific enough to start without thinking.>

## In progress / half-done
<Files partly written, functions stubbed, tests failing and why.>

## Git state
- Branch: <name>
- Last commit: <hash and message>
- Uncommitted changes: <none | list>

## How to verify the current state
<Exact commands and the expected output.>

## Environment state
- Which .env keys are set: <names only, never values>
- DRY_RUN: <true | false>
- Database: <empty | migrated | has N jobs and M contacts>

## Known issues and blockers
<List, with what was already tried.>

## Questions waiting for Abhishek
<List, or none.>
```

### 16.3 Start-of-session ritual (every agent, every time)

1. Read `docs/HANDOFF.md`, `docs/PROGRESS.md` and `docs/DECISIONS.md`. Skim `docs/PLAN.md` for the current phase.
2. Run `git status` and `git log -10 --oneline`.
3. Run `make test` and confirm the state matches what HANDOFF.md claims. If it does not, record the mismatch in HANDOFF.md first, then fix it before building anything new.
4. Only then continue from "Next exact step".

### 16.4 During work

- Work on a branch per phase (`phase-N-<name>`). Merge to `main` only when the phase's acceptance criteria pass, and tag it `phase-N-done`.
- Commit small and often with messages like `phase-3: add instructor scoring schema`. Checkpoint after every finished component, and at least every 30-45 minutes of work.
- Never leave `main` broken. Half-finished work stays on the phase branch, and if tests must fail temporarily, say so in HANDOFF.md.
- Record every deviation from the plan in `docs/DECISIONS.md` at the moment it happens.
- Do not rely on conversation context for anything that matters. If it matters, it goes in a doc or a code comment.

### 16.5 When a limit is close

Stop starting new work. Finish or safely stub the current function, get to a state where tests pass (or clearly record which fail and why), rewrite `docs/HANDOFF.md`, update `docs/PROGRESS.md`, and commit. The commit must be the last thing the agent does. A clean handoff is worth more than another half-built component.

### 16.6 Phase completion checklist (adds to every acceptance gate in section 11)

- [ ] Acceptance criteria for the phase pass
- [ ] `make test` and `make lint` pass
- [ ] `docs/phases/phase-N.md` written
- [ ] `docs/PROGRESS.md`, `docs/RUNBOOK.md` and `docs/DECISIONS.md` updated
- [ ] `docs/HANDOFF.md` rewritten for the next phase
- [ ] Merged to `main` and tagged `phase-N-done`

### 16.7 First instruction to any agent

Change the line in section 15 to: "If `docs/HANDOFF.md` exists, follow the start-of-session ritual in 16.3. If it does not exist, create the `docs/` files from 16.1 and implement Phase 1."

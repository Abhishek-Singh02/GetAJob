# Runbook

## Prerequisites
- Python 3.11+ (worked on 3.14)
- Node 18+ (worked on 25)
- For live sends: two Gmail accounts with app passwords
- For scoring: OmniRoute running with an OpenAI-compatible endpoint

## Install
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cd web && npm install && cd ..
cp .env.example .env            # then fill in secrets
cp web/.env.local.example web/.env.local
```

## Database
```bash
make migrate      # alembic upgrade head -> data/jobapply.db (WAL)
make reset-db     # delete + recreate the DB
```
Migration env: `PYTHONPATH=$(pwd) alembic -c backend/alembic.ini upgrade head`.

The `scrape_sources` / `scrape_runs` migration (`b2c7d1e4f908`) is
idempotent - it inspects the live schema first, so it is safe to re-run. The
ATS columns migration (`c3d8f2a19b74`) is idempotent too.

The app also patches its own schema drift: `backend/app/db.py` compares the
models with the live schema and adds any missing column with `ALTER TABLE`,
so a forgotten `make migrate` cannot break a scrape run.

Backup before experimenting with the live database:
```bash
cp data/jobapply.db /var/folders/.../jobapply.db.bak   # or any path you own
```

## Run
```bash
make api          # FastAPI on http://127.0.0.1:8000  (docs at /docs)
make web          # Next.js on http://localhost:3000
```
The API starts APScheduler (scrape 2x/day, inbox poll every 10 min, follow-ups
daily). Set `DISABLE_SCHEDULER=1` to turn it off.

## Test / lint
```bash
make test         # pytest backend/tests
make lint         # python compileall + tsc --noEmit
```

## Daily loop
1. Open http://localhost:3000 - it lands on the Dashboard.
2. Read the "Needs attention" items (paused account, high bounce rate, queue
   built but not sent, jobs awaiting score, campaign off, allowlist state).
   Each item links straight to the page where you fix it.
3. Check "Today's capacity" (sends left per account) and the LIVE / DRY RUN
   and send-window pills.
4. Open http://localhost:3000/today.
5. Check the account cards; resume a paused account on `/accounts` if needed.
6. **Build queue** -> read the preview -> **Skip** anything unwanted.
7. **Start today's run**. The sender sends one email every 2-5 min inside the
   `sending.window` (default 10:00-17:30 IST, Mon-Fri). While running, `/today`
   shows the time of the next send under the run card.
8. **Stop** halts after the current message.
9. Review `/companies` (who was contacted today) and `/log` (status, errors).

Re-running "Build queue" on the same day is safe: companies already emailed
today are skipped. The Dashboard refreshes itself every 15 seconds.

## Job scraping loop
The Scraper page (http://localhost:3000/scraper) is the control center. It
auto-refreshes every 5 seconds.

Daily:
1. **Scrape everything** (portals + enabled company boards).
2. **Score new jobs** (up to 20 pending jobs per click; repeat for more), or
   open `/jobs` and use the **Score all jobs** panel to run the whole backlog
   in the background and stop it when you want.
3. Review `/jobs`, shortlist what fits, pick Resume A or B.

Weekly:
4. **Discover new sources** - probes `scraping.company_sources.discovery_limit`
   companies for an ATS board or career page and registers what it finds.
   Run it a few times to cover more of the sheet, or raise the limit.
5. Turn **Off** any board that errors; delete the ones that are not job
   boards (trash icon).

Once (after changing resumes):
6. **Build profiles** - re-extracts the resume profiles with the LLM.

API equivalents:
```bash
curl -X POST "localhost:8000/scrape/run"                       # both
curl -X POST "localhost:8000/scrape/run?sources=false"         # portals only
curl -X POST "localhost:8000/scrape/run?portals=false"         # company boards only
curl -X POST "localhost:8000/scrape/run?portals=false&max_sources=5"
curl -X POST "localhost:8000/scrape/sources/refresh?limit=25"   # discover boards
curl "localhost:8000/scrape/sources"                            # list boards
curl -X PATCH "localhost:8000/scrape/sources/3" \
  -H 'Content-Type: application/json' -d '{"enabled": false}'   # disable
curl -X DELETE "localhost:8000/scrape/sources/3"                # remove
curl "localhost:8000/scrape/runs?limit=10"                      # run history
curl "localhost:8000/scrape/status"                             # counters
curl -X POST "localhost:8000/jobs/profiles/build"               # resume profiles
curl -X POST "localhost:8000/jobs/score?limit=50"               # score jobs
curl -X POST "localhost:8000/jobs/score/start"                 # score every pending job
curl -X POST "localhost:8000/jobs/score/stop"                  # stop that run
curl "localhost:8000/jobs/score/status"                        # progress + rejection reasons
curl "localhost:8000/jobs/count"                               # total jobs + pending score
```
`POST /scrape/run` returns immediately with a run id; the work continues in
the background. `GET /scrape/runs` shows the outcome. Only one scrape runs at
a time - a second request while one is active returns `409`.

Scheduling: APScheduler runs a scrape at 08:00 and 18:00, recorded with
`trigger="scheduler"`. It honours `scraping.portals.enabled`,
`scraping.company_sources.enabled` and `scraping.company_sources.max_per_run`.

Speed and politeness live in `config.yaml -> scraping`:
`source_concurrency` (boards fetched at the same time, default 8) and the
`http` block (`timeout_seconds`, `per_host_delay_seconds`, `max_retries`,
`backoff_seconds`). Boards are fetched with one shared HTTP client that
reuses connections and asks for conditional GETs, so an unchanged board costs
a 304 instead of a full download. The ETag / Last-Modified validators are
stored per source in `ScrapeSource.etag`.

## Common tasks
- Import HR sheet (API): `POST /import/contacts` (multipart `file` +
  `column_mapping_json`, e.g.
  `{"company":"Company","name":"Name","email":"Email","role":"Title","domain":"Domain"}`).
  `company` and `email` are required. Re-importing the same sheet is safe -
  existing emails are skipped. Or call `importer.import_hr_sheet(path, mapping)`.
  The `domain` column is also what ATS discovery uses.
- Scrape now: `POST /scrape/run` (see "Job scraping loop").
- Extract resume profiles: `POST /jobs/profiles/build` (once per resume).
- Score pending jobs: `POST /jobs/score` (up to 200 per call, synchronous).
- Score the whole backlog in the background: `POST /jobs/score/start`, stop it
  with `POST /jobs/score/stop`, watch `GET /jobs/score/status`. The status
  payload includes a `reasons` breakdown (`location`, `role`, `salary`,
  `keywords`, `profiles`, `error`) so a run that scores nothing is explainable.
- Why the Jobs page shows 200 rows: the table requests `limit=200`. The line
  above it shows the real total from `GET /jobs/count`; narrow the filters to
  reach the rest.
- Build today's queue: `POST /queue/build` (dashboard `/today`).
- Start/stop a run: `POST /runs/start`, `POST /runs/stop`.
- Poll inbox / follow-ups: `POST /tracker/poll`, `POST /tracker/followups`.
- Company list / summary: `GET /companies`, `GET /companies/summary`.
- Dashboard snapshot (funnel, trend, actions): `GET /overview`.

## Sheet campaign (account B)
`config.yaml -> queue.sheet_campaign`:
```yaml
sheet_campaign:
  enabled: true
  companies_per_day: 10
  contacts_per_company_per_day: 1
```
When enabled, each day's queue targets only `companies_per_day` companies that
have not been contacted today, prioritising companies never contacted before,
with at most `contacts_per_company_per_day` contact(s) per company. Off by
default.

## Safety
- Live sending is ON (`DRY_RUN=false`) but gated by
  `config.yaml -> queue.allowed_contact_emails`. Only addresses on that list
  can ever be queued. Do not clear it while `DRY_RUN=false`.
- To rehearse, set `DRY_RUN=true`: the sender writes
  `data/outbox/email-<id>.eml` instead of sending. Inspect one with any mail
  client.
- Never commit `.env`, `data/`, or `web/.env.local` (in `.gitignore`).
- Scraping is read-only against job boards. Disable a board that errors
  instead of retrying it forever.

## Email validation
Every stored contact carries `email_valid` (syntax OK), `mx_ok` (MX record
exists for the domain), `is_role_address` (admin/support/info/etc.) and
`validated_at` (last time it was checked). On-demand:

```bash
# Validate every contact (takes ~2s each, rate-limited by DNS cache)
curl -X POST "localhost:8000/contacts/validate"

# Validate only contacts never validated (or re-validating after a DNS change)
curl -X POST "localhost:8000/contacts/validate?unvalidated_only=true"
```

The queue now skips any contact with `email_valid = false` in both the
account-A (application) and account-B (outreach) paths. Contacts with no MX
record (`mx_ok = false`) are still queued but flagged - catch-all domains
accept everything, so MX is only a first filter; bounce suppression is the
real safety net (tracker marks `BOUNCED` and suppresses that contact going forward).

```bash
# See which contacts are invalid (so you can fix or drop them)
curl "localhost:8000/contacts?valid=false"
```


## Reset a stuck state
- If a run looks stuck: `POST /runs/stop`. Emails left in `sending` (from a hard
  crash) can be manually reset to `queued`; the unique constraint still prevents
  duplicates.
- If a scrape looks stuck: `GET /scrape/status` shows `running: true` and the
  active run id. `POST /scrape/run` returns `409` while a run holds the lock.
  The lock is released when the run finishes or the API process restarts.
- If a board keeps failing: `PATCH /scrape/sources/{id}` with
  `{"enabled": false}`, or delete it entirely.
